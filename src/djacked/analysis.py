"""Audio analysis (librosa, no ML): beat grid, downbeats, sections, and hot cues per section.

`analyse()` runs in worker processes, so it only takes and returns plain data."""
import os
import subprocess

import numpy as np

from .config import AUDIO_SR


VERSION = 5  # bump when results change: older analyses in djacked-library.json are redone (2: kick-fitted grid, key; 3-4: features; 5: tempo without Spotify BPM, non-4/4-kick grids)


def quiet_worker():
    """Worker-process initializer: workers write to the terminal the TUI draws on (their stderr is the real tty),
    so library warnings (numba, librosa) would print over the screen. Errors still reach the app via the futures."""
    import warnings
    warnings.simplefilter("ignore")
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.dup2(devnull, 2)


def ffmpeg_audio(args, path):
    """Run ffmpeg; a file it can't read raises ValueError with ffmpeg's reason ("Invalid data found when processing
    input"), not the whole command line."""
    run = subprocess.run(args, capture_output=True)
    if run.returncode:
        import re
        lines = [ln for ln in run.stderr.decode(errors="replace").splitlines() if ln.strip()]
        # the first line is the specific one ("Failed to read frame size…"); later ones repeat "Invalid argument"
        reason = re.sub(r"^\[[^\]]*\]\s*", "", lines[0]) if lines else f"ffmpeg exit {run.returncode}"
        raise ValueError(f"can't read the audio: {reason} (damaged, empty or not an audio file?)")
    return run


def decode(path):
    """Any audio file -> mono float32 at AUDIO_SR, resampled by ffmpeg (half the memory of 44.1 kHz stereo)."""
    raw = ffmpeg_audio(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(AUDIO_SR), "-"], path).stdout
    return np.frombuffer(raw, dtype=np.float32)


def decode_measured(path):
    """decode(path) and the EBU R128 loudness of the original file in the same ffmpeg run: the ebur128 filter sees the
    file's own channels and rate, the analysis gets mono AUDIO_SR after it. A separate loudness pass decoded every
    file twice (+45 % analysis time). Returns (samples, {"lufs", "peak" (sample peak, linear)} or None)."""
    run = ffmpeg_audio(["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-i", str(path), "-af", "ebur128=peak=sample",
                        "-f", "f32le", "-ac", "1", "-ar", str(AUDIO_SR), "-"], path)
    return np.frombuffer(run.stdout, dtype=np.float32), parse_loudness(run.stderr.decode(errors="replace"))


def parse_loudness(log):
    """{"lufs", "peak"} from the summary ffmpeg's ebur128 filter prints at the end, or None. Track gain for
    ReplayGain 2 tags = -18 - LUFS."""
    import re
    summary = log.rsplit("Summary:", 1)[-1]
    i, peak = re.search(r"I:\s+(-?[\d.]+) LUFS", summary), re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    if not i or "Summary:" not in log:
        return None
    return {"lufs": float(i[1]), "peak": round(10 ** (float(peak[1]) / 20), 6) if peak and peak[1] != "-inf" else None}


def loudness(path):
    """EBU R128 loudness of a file on its own (analyse() measures it while decoding)."""
    return decode_measured(path)[1]


def comb(x, fps, bpms):
    """Fourier coefficient of signal x (fps frames/s) at each tempo: |z| = how strongly x pulses at that tempo,
    angle(z) = where the beats sit."""
    t = np.arange(len(x)) / fps
    return np.concatenate([np.exp(-2j * np.pi * np.outer(c / 60, t)) @ x
                           for c in np.array_split(np.asarray(bpms, float), max(1, len(bpms) // 40))])


def scan_tempo(x, fps, lo=70, hi=180, step=0.5, window=30, top=3):
    """The `top` strongest pulse rates of x between lo and hi BPM, from the whole track and without any guess.
    Comb magnitudes are summed over `window`-second pieces: a piece's peak is ~4 BPM wide, so 0.5 BPM steps
    can't miss it (one comb over a 5-minute track has 0.2 BPM wide peaks), and a slow drift doesn't split it."""
    bpms = np.arange(lo, hi + step / 2, step)
    w = max(1, int(window * fps))
    mag = sum(np.abs(comb(x[i:i + w] - x[i:i + w].mean(), fps, bpms)) for i in range(0, max(1, len(x) - w // 2), w))
    peaks = [i for i in range(1, len(bpms) - 1) if mag[i] >= mag[i - 1] and mag[i] > mag[i + 1]]
    return [float(bpms[i]) for i in sorted(peaks, key=lambda i: -mag[i])[:top]]


def best_tempo(kick, fps, guesses, multiples=(1, 2, 0.5, 1.5, 2 / 3)):
    """The constant tempo the kick drum fits best. Candidates: each guess (beat tracker, Spotify) and its
    x2, x1/2, x3/2, x2/3 (trackers often lock onto a wrong multiple), each fine-tuned within +-2 %.
    Returns (bpm, first beat time in s)."""
    x, best = kick - kick.mean(), (0, None, None)
    for g in {round(g * m, 2) for g in guesses if g for m in multiples if 70 <= g * m <= 180}:
        bpms = g * (1 + np.linspace(-0.02, 0.02, 81))
        # then +-0.3 BPM in 0.01 steps (a peak can sit just past the +-2 % edge: tracker 129.2 -> 131.78 for a
        # 132 BPM track) and +-0.01 in 0.0005 steps; +-0.3 stays inside the peak's main lobe (~+-0.5 BPM).
        bpms = bpms[np.abs(comb(x, fps, bpms)).argmax()] + np.linspace(-0.3, 0.3, 61)
        bpms = bpms[np.abs(comb(x, fps, bpms)).argmax()] + np.linspace(-0.01, 0.01, 41)
        z = comb(x, fps, bpms)
        i = np.abs(z).argmax()
        if abs(z[i]) > best[0]:
            best = (abs(z[i]), bpms[i], z[i])
    _, bpm, z = best
    if bpm is None:  # no candidate (empty tempo scan): callers fall back to the tracked beats
        return None, None
    period = 60 / bpm
    return bpm, (-np.angle(z) / (2 * np.pi) * period) % period


def beat_phase(env, fps, period):
    """First beat time (s) of a grid with this period: the beat phase holding the most of env's energy, searched
    over the whole beat (rhythms with off-beat kicks fool the comb's angle, snares and hats don't)."""
    ph = (np.arange(len(env)) / fps / period) % 1
    hist, edges = np.histogram(ph, bins=100, range=(0, 1), weights=np.maximum(0, env - np.median(env)))
    hist = np.convolve(np.concatenate([hist[-2:], hist, hist[:2]]), np.ones(5) / 5, "valid")  # circular smoothing
    return float(edges[hist.argmax()] + 0.005) * period


def snap_phase(y, sr, first, period):
    """Move the grid onto the kick's attack: the STFT frames used for the tempo are 93 ms wide and centred,
    so their energy rises ~30-50 ms before the kick. Searches only +-1/4 beat (never flips to the off-beat bass)."""
    from scipy.signal import butter, sosfiltfilt
    low = sosfiltfilt(butter(4, 120, fs=sr, output="sos"), y)
    hop = 64  # ~3 ms resolution
    env = np.sqrt(np.convolve(low ** 2, np.ones(hop) / hop, "same")[::hop])
    rise = np.maximum(0, np.diff(env, prepend=env[0]))  # steepest energy rise = the attack
    off = ((np.arange(len(rise)) * hop / sr - first) / period + 0.5) % 1 - 0.5  # beat phase vs the coarse grid
    hist, edges = np.histogram(off, bins=100, range=(-0.25, 0.25), weights=rise)
    hist = np.convolve(hist, np.ones(5) / 5, "same")
    return (first + (edges[hist.argmax()] + 0.0025) * period) % period


def on_beat(kick, fps, first, period, window=20):
    """Share of kick energy within 8 % of a beat of the grid, per `window` seconds (chance level ~16 %)."""
    ph = ((np.arange(len(kick)) / fps - first) / period + 0.5) % 1 - 0.5
    w = int(window * fps)
    return [kick[i:i + w][np.abs(ph[i:i + w]) < 0.08].sum() / (kick[i:i + w].sum() + 1e-9)
            for i in range(0, max(1, len(kick) - w // 2), w)]


MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])  # Krumhansl-Kessler
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def detect_key(chroma):
    """(pitch class 0-11, mode 1=major/0=minor) whose key profile best matches the average chroma."""
    c = chroma.mean(1)
    scores = [(np.corrcoef(np.roll(prof, k), c)[0, 1], k, mode) for mode, prof in ((1, MAJOR), (0, MINOR)) for k in range(12)]
    _, k, mode = max(scores)
    return int(k), mode


def lin(x, lo, hi):
    """x mapped linearly to 0..1 between lo and hi (hi < lo = falling), clipped."""
    return float(np.clip((x - lo) / (hi - lo), 0, 1))


def zcr(y, hop):
    """Zero-crossing rate per hop (numpy: librosa's numba zero_crossings segfaults here, like beat_track in 1.0.1)."""
    sign, n = np.signbit(y), len(y) // hop
    return np.add.reduceat((sign[1:] != sign[:-1]).astype(np.float32), np.arange(0, n * hop, hop))[:n] / hop


def estimate_features(y, S, sr, hop, bpm, key=None):
    """Local estimates of the six DJ features (0..1) for tracks ReccoBeats doesn't know.
    Hand-made formulas, scaled on 18 house tracks that have ReccoBeats values: energy r=0.74, acousticness r=0.78,
    danceability weak (r~0.3). Valence / liveness / speechiness follow textbook cues (mode + tempo + brightness,
    dynamic range, syllable-rate modulation) but couldn't be checked on that set: roughest of all."""
    import librosa
    fr = librosa.fft_frequencies(sr=sr, n_fft=2048)
    P = S ** 2
    db = 20 * np.log10(librosa.feature.rms(S=S)[0] + 1e-9)
    act = db > db.max() - 40  # ignore silence
    if not act.any():
        return {}
    loud, dr = db[act].mean(), db[act].std()
    flat = librosa.feature.spectral_flatness(S=S)[0][act].mean()
    onset = librosa.onset.onset_strength(S=librosa.amplitude_to_db(S), sr=sr)
    x = (onset - onset.mean()).astype(np.float64)  # numpy, not librosa.autocorrelate: its numba abs2 warns/misbehaves
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * len(x))) ** 2)[:int(sr / hop * 2)]
    ac /= ac[0] + 1e-9
    pulse = ac[int(sr / hop * 60 / 180):int(sr / hop * 60 / 70)].max()  # beat regularity, 70-180 BPM lags
    low = P[fr < 150].sum() / (P.sum() + 1e-9)
    energy = 0.45 * lin(loud, -30, -10) + 0.35 * lin(dr, 10, 3) + 0.20 * lin(flat, 0, 0.08)  # loud, compressed, noisy
    dance = (0.4 * lin(pulse, 0.1, 0.8) + 0.3 * float(np.exp(-(((bpm or 0) - 122) / 30) ** 2))
             + 0.3 * lin(low, 0.2, 0.8))  # steady pulse, dance tempo, bass
    acoustic = (lin(onset.mean(), 3.2, 1.5) + lin(flat, 0.08, 0) + lin(zcr(y, hop).std(), 0.15, 0.02)) / 3  # soft, tonal
    # valence: major mode, faster, brighter = happier (the classic music-emotion cues)
    centroid = np.log(librosa.feature.spectral_centroid(S=S, sr=sr)[0][act].mean() + 1e-9)
    major = 0.5 if not key else float(key[1])
    valence = 0.4 * major + 0.3 * lin(bpm or 100, 60, 140) + 0.3 * lin(centroid, 7.0, 8.4)
    # liveness: wide dynamic range (crowd, room, unmastered). Not the "dynamic grid" flag: the beat tracker also
    # sets it on steady house tracks that slip at breaks (scored them up to 0.57 live)
    live = 0.05 + 0.5 * lin(dr, 8.5, 16)
    # speechiness: speech pauses + syllable rate in the speech band (300-3400 Hz), the classic speech/music cues:
    # share of quiet frames per second, and 3-6 Hz loudness modulation (music: <=0.23 / <=0.36, speech ~0.5 / ~0.55)
    rms = np.sqrt(P[(fr > 300) & (fr < 3400)].sum(0))
    w = int(sr / hop)
    quiet = np.mean([np.mean(rms[i:i + w] < 0.5 * rms[i:i + w].mean()) for i in range(0, max(1, len(rms) - w), w)])
    e = rms / (rms.mean() + 1e-9)
    spec, mf = np.abs(np.fft.rfft(e - e.mean())), np.fft.rfftfreq(len(e), hop / sr)
    mod = spec[(mf > 3) & (mf < 6)].sum() / (spec[(mf > 0.5) & (mf < 12)].sum() + 1e-9)
    speech = 0.03 + 0.9 * (0.5 * lin(quiet, 0.25, 0.55) + 0.5 * lin(mod, 0.37, 0.55))
    return {"energy": round(float(np.clip(0.18 + energy, 0, 1)), 3),
            "danceability": round(float(np.clip(0.255 + 0.7 * dance, 0, 1)), 3),
            "valence": round(float(np.clip(0.35 + 0.8 * valence, 0, 1)), 3),
            "acousticness": round(acoustic ** 5, 3),
            "liveness": round(float(np.clip(live, 0, 1)), 3),
            "speechiness": round(float(np.clip(speech, 0, 1)), 3)}


def structure(y, bpm_hint=None):
    """Beat grid, downbeats, key and labelled sections (Intro/Vocal/Chorus/Bridge/Outro) of mono audio at AUDIO_SR.
    Heuristic, no ML: sections come from repetition + energy, snapped to 4-bar phrases."""
    import librosa
    from scipy.cluster.hierarchy import fcluster, linkage
    sr, hop = AUDIO_SR, 512
    fps, dur = sr / hop, len(y) / sr
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    low = S[librosa.fft_frequencies(sr=sr, n_fft=2048) < 150].sum(0)
    kick = np.maximum(0, np.diff(low, prepend=low[0]))  # kick/bass onsets: what a DJ grid follows
    onset = librosa.onset.onset_strength(y=y, sr=sr)
    tracked, beats = librosa.beat.beat_track(onset_envelope=onset, sr=sr, start_bpm=bpm_hint or 120, units="time")
    if len(beats) < 16:
        return {"bpm": None, "grid": np.array([]), "downbeats": np.array([]), "sections": [(0.0, dur, "Vocal")],
                "dynamic": False, "meter": 4, "key": None, "features": estimate_features(y, S, sr, hop, None)}
    # Constant grid (like DJ software) when the kick sits on it through the track. The beat tracker's beats can't
    # judge this: it bends them towards its own first guess, so a better tempo (often Spotify's) would always lose.
    bpm, first = best_tempo(kick, fps, [float(np.atleast_1d(tracked)[0]), bpm_hint])
    steady = False
    if bpm:  # None when no guess times a multiple lands in 70-180 BPM
        period = 60 / bpm
        hits = on_beat(kick, fps, first, period)  # judged on the same (early) envelope the phase came from
        steady = np.mean(np.array(hits) >= 0.3) >= 0.85
    if not steady:  # rescue: without a (right) Spotify BPM the true tempo may be no candidate at all when the
        # tracker is >2 % off (a steady 126 BPM track came out 123 BPM with a 3-piece grid). Try the strongest
        # pulse rates of a guess-free scan, but only keep one the kick sits on clearly (70 %, not 30 %): sparse
        # patterns (hip-hop kicks on 1 and the and-of-3) fit a wrong rate at 50 % and must stay on the old path.
        b2, f2 = best_tempo(kick, fps, scan_tempo(kick - kick.mean(), fps), multiples=(1,))
        if b2 and np.mean(np.array(on_beat(kick, fps, f2, 60 / b2)) >= 0.7) >= 0.85:
            bpm, first, period, steady = b2, f2, 60 / b2, True
    if not steady:  # no four-on-the-floor kick (hip-hop, breakbeats, DnB): the full onset envelope (kick + snare
        # + hats) still pulses at the tempo. Constant grid if half its energy sits on the beats in 85 % of windows.
        b3, _ = best_tempo(onset, fps, scan_tempo(onset - onset.mean(), fps), multiples=(1,))
        f3 = beat_phase(onset, fps, 60 / b3) if b3 else 0
        if b3 and np.mean(np.array(on_beat(onset, fps, f3, 60 / b3)) >= 0.5) >= 0.85:
            bpm, first, period, steady = b3, f3, 60 / b3, True
    if steady:
        grid, dynamic = np.arange(snap_phase(y, sr, first, period), dur, period), False
    else:  # live band / tempo changes / no four-on-the-floor kick: follow the tracked beats, filling gaps, extending
        period = float(np.median(np.diff(beats)))
        filled = [beats[0]]
        for b in beats[1:]:
            steps = max(1, round((b - filled[-1]) / period))
            filled += list(np.linspace(filled[-1], b, steps + 1)[1:])
        head = np.arange(filled[0] - period, 0, -period)[::-1]
        tail = np.arange(filled[-1] + period, dur, period)
        grid, dynamic = np.concatenate([head, filled, tail]), True
    # downbeat = the beat phase (of 4) where the kick/bass hits hardest and the harmony changes most
    # a snapped grid sits on the attack, up to 3 frames after the STFT envelope's peak; tracked beats sit on the peak
    chroma = librosa.feature.chroma_stft(S=S ** 2, sr=sr, tuning=0.0)  # tuning=None runs piptrack: numba segfault
    early = kick if dynamic else np.maximum.reduce([np.roll(kick, s) for s in range(4)])
    frames = np.clip(librosa.time_to_frames(grid, sr=sr, hop_length=hop), 0, len(kick) - 1)
    # harmony only for constant grids (where the kick-only choice was measured as a coin toss); tracked grids of live
    # or classical music keep the kick-only choice (real-audio check: changed, unverifiable, on a waltz and Tchaikovsky)
    meter = 4 if dynamic else detect_meter(chroma, frames)  # beats per bar: 3 only on clear evidence (waltz)
    phase = downbeat_phase(early[frames], chroma, frames, harmony=not dynamic, beats=meter)
    downbeats = grid[phase::meter]
    # sections: bar-synchronous timbre+harmony, agglomerative segmentation
    def z(m):
        return (m - m.mean(1, keepdims=True)) / (m.std(1, keepdims=True) + 1e-9)
    feats = np.vstack([z(chroma), z(librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13, hop_length=hop))])
    rms = librosa.feature.rms(S=S)[0]
    bar_frames = librosa.time_to_frames(downbeats, sr=sr, hop_length=hop)
    bar_frames = bar_frames[bar_frames < feats.shape[1]]
    F = librosa.util.sync(feats, bar_frames, aggregate=np.median)
    E = librosa.util.sync(rms[None], bar_frames, aggregate=np.mean)[0]
    K = librosa.util.sync(kick[None], bar_frames, aggregate=np.mean)[0]  # kick/bass drive per bar
    starts = np.concatenate([[0.0], downbeats[:len(bar_frames)]])  # column i starts at starts[i]
    nb = F.shape[1]
    bounds = librosa.segment.agglomerative(F, int(np.clip(nb // 8, 3, 12)))
    cols = [0]  # column 0 = lead-in before the first downbeat, part of the first section
    for c in sorted({1 + int(round((b - 1) / 4)) * 4 for b in bounds if b > 0}):  # snap to 4-bar phrases
        if c - cols[-1] >= 4 and nb - c >= 4:  # every section at least 4 bars
            cols.append(c)
    segs = list(zip(cols, cols[1:] + [nb]))
    seg_f = np.stack([F[:, a:b].mean(1) for a, b in segs])
    seg_e = np.array([E[a:b].mean() for a, b in segs])
    seg_k = np.array([K[a:b].mean() for a, b in segs])
    groups = (fcluster(linkage(seg_f, "average", metric="cosine"), t=max(2, round(len(segs) * 0.6)), criterion="maxclust")
              if len(segs) >= 3 else np.arange(len(segs)))
    labels = ["Vocal"] * len(segs)
    mid = range(1, len(segs) - 1) if len(segs) >= 3 else range(len(segs))
    repeated = {g for g in set(groups[list(mid)]) if list(groups[list(mid)]).count(g) >= 2}
    if repeated:  # chorus = the loudest section type that repeats
        chorus = max(repeated, key=lambda g: seg_e[[i for i in mid if groups[i] == g]].mean())
        for i in mid:
            if groups[i] == chorus:
                labels[i] = "Chorus"
    else:
        for i in mid:
            if seg_e[i] >= 0.9 * seg_e[list(mid)].max():
                labels[i] = "Chorus"
    once = [i for i in mid if labels[i] != "Chorus" and list(groups).count(groups[i]) == 1
            and 0.4 <= starts[segs[i][0]] / dur <= 0.85]
    if once:  # bridge = a one-off section in the second half
        labels[once[-1]] = "Bridge"
    if len(mid) and len(segs) >= 3:  # breakdown = the drums drop out mid-track; drop = the full beat coming back
        ref = np.percentile(seg_k[list(mid)], 75)
        for i in mid:
            if seg_k[i] < 0.35 * ref:
                labels[i] = "Breakdown"
            elif i > 0 and labels[i - 1] == "Breakdown" and seg_k[i] >= 0.7 * ref:
                labels[i] = "Drop"
    if len(segs) >= 3:
        labels[0], labels[-1] = "Intro", "Outro"
    sections = []
    for (a, b), lab in zip(segs, labels):
        t0, t1 = float(starts[a]), float(starts[b]) if b < len(starts) else dur
        if sections and sections[-1][2] == lab:
            sections[-1] = (sections[-1][0], t1, lab)
        else:
            sections.append((t0, t1, lab))
    return {"bpm": float(60 / period), "grid": grid, "downbeats": downbeats, "sections": sections, "dynamic": dynamic,
            "meter": meter, "key": (key := detect_key(chroma)), "features": estimate_features(y, S, sr, hop, 60 / period, key)}


def beat_change(chroma, frames):
    """Harmonic novelty entering each beat (1 - cosine of consecutive beat-averaged chroma)."""
    beat_chroma = np.stack([chroma[:, a:b].mean(1) if b > a else chroma[:, min(a, chroma.shape[1] - 1)]
                            for a, b in zip(frames, list(frames[1:]) + [chroma.shape[1]])], 1)
    unit = beat_chroma / (np.linalg.norm(beat_chroma, axis=0, keepdims=True) + 1e-9)
    return np.concatenate([[0.0], 1 - (unit[:, 1:] * unit[:, :-1]).sum(0)])


def detect_meter(chroma, frames):
    """3 when the harmony clearly changes every 3 (and 6) beats rather than every 4 (and 8), else 4.
    Measured: a real waltz 0.53/0.45 at lags 3/6 vs -0.10/-0.05 at 4/8; every 4/4 track (synthetic bench, real jazz,
    hip-hop, pop, ragtime) <= 0.19 at lag 3. Conservative: a wrong 3/4 would wreck a 4/4 grid, a missed one keeps
    the old 4/4 behaviour."""
    if len(frames) < 32:
        return 4
    nov = beat_change(chroma, frames)[1:]
    nov = nov - nov.mean()
    energy = float(np.dot(nov, nov)) + 1e-9

    def ac(lag):
        return float(np.dot(nov[:-lag], nov[lag:])) / energy
    a3, a4, a6, a8 = ac(3), ac(4), ac(6), ac(8)
    return 3 if a3 >= 0.35 and a6 >= 0.3 and a3 - a4 >= 0.3 and a6 - a8 >= 0.3 else 4


def downbeat_phase(kick_at, chroma, frames, harmony=True, beats=4):
    """Which beat of 4 is the one: the phase with the most kick/bass AND the most harmonic change (chords and bass
    notes change on the one). Each score counts as its excess over the 4-phase mean, so a four-on-the-floor kick
    (the same on every beat: the old kick-only choice was a coin toss, 2 beats off on most house tracks) leaves the
    choice to the harmony, while a bass hit on the one still wins over a flat chord sequence."""
    change = beat_change(chroma, frames)  # novelty entering each beat
    score = np.zeros(beats)
    for x in (np.asarray(kick_at, float), change) if harmony else (np.asarray(kick_at, float),):
        per = np.array([x[p::beats].mean() if len(x[p::beats]) else 0 for p in range(beats)])
        score += per / (per.mean() + 1e-9) - 1
    return int(np.argmax(score))


def tempo_markers(downbeats, tol=0.03):
    """Fewest constant-tempo pieces whose bars stay within tol seconds of the tracked downbeats.
    (One marker per bar would copy the beat tracker's ~23 ms jitter into the grid.)"""
    db, out, i = np.asarray(downbeats), [], 0
    while i < len(db) - 1:
        j, best = i + 2, None
        while j <= len(db):
            x = np.arange(j - i)
            slope, start = np.polyfit(x, db[i:j], 1)
            if j - i > 2 and np.abs(start + slope * x - db[i:j]).max() > tol:
                break
            best, j = (start, slope, j), j + 1
        start, slope, j = best
        out.append([round(float(start), 3), round(240 / float(slope), 2)])
        i = j - 1  # the next piece starts on this piece's last bar
    return out


def analyse(path, bpm_hint=None, measure_loudness=False):
    """Beat grid + auto hot cues (one per section, on its first downbeat) for DJ software. Runs in a worker process."""
    # loudness only when asked (ReplayGain on): measuring it costs ~0.2 s a track, +26-34 % analysis time
    y, loud = decode_measured(path) if measure_loudness else (decode(path), None)
    if not len(y) or np.abs(y).max() < 1e-3:  # below -60 dB: an empty/broken file, not a quiet song
        raise ValueError("the file is silent (no audio in it)")
    s = structure(y, bpm_hint)
    db = [float(x) for x in s["downbeats"]]
    info = {"duration": round(len(y) / AUDIO_SR, 3), "key": s["key"], "features": s["features"], "version": VERSION,
            "loudness": loud, "meter": s["meter"]}  # file length for the XML; key: (pitch, mode)
    if not db:
        return {"bpm": s["bpm"], "tempo": [], "cues": [], **info}  # no beat found: BPM only (or none)
    # constant grid: one marker on the first downbeat (DJ software extends it); live drummer: piecewise fit
    tempo, bpm = [[round(db[0], 3), round(s["bpm"], 2)]], s["bpm"]
    if s["dynamic"]:
        tempo = tempo_markers(db)
        lens = np.diff([m[0] for m in tempo] + [db[-1]])
        main = tempo[int(np.argmax(lens))]
        same = sum(n for m, n in zip(tempo, lens) if abs(m[1] - main[1]) <= 0.01 * main[1])
        if same >= 0.85 * sum(lens):  # steady track; short pieces are the tracker slipping half a beat at breaks
            bar = 240 / main[1]
            tempo, bpm = [[round(main[0] % bar, 3), main[1]]], main[1]  # first bar of the main grid
        else:
            bpm = float(np.average([m[1] for m in tempo], weights=lens))
    cues = []
    for a, b, lab in s["sections"]:
        start = next((d for d in db if d >= a - 0.05), None)  # the first section starts at 0.0: snap to bar 1
        if start is not None and start < b:
            if len(tempo) == 1:  # keep cues exactly on the exported grid
                g0, bar = tempo[0][0], 60 * s["meter"] / tempo[0][1]
                start = g0 + max(0, round((start - g0) / bar)) * bar
            cues.append([round(start, 3), lab])
    if len(cues) > 8:  # 8 hot cue pads: keep the first 7 and always the Outro
        cues = cues[:7] + cues[-1:]
    return {"bpm": bpm, "tempo": tempo, "cues": cues,
            "loops": mix_loops(cues, s["sections"], tempo, db, info["duration"], s["meter"]),
            **info}


def mix_loops(cues, sections, tempo, downbeats, dur, beats=4):
    """Loops for mixing in and out: 8 bars (4 if the part is shorter) from the Intro cue and from the Outro cue.
    [[start, end, name]] in seconds, on the exported grid (one tempo) or on the tracked downbeats."""
    out = []
    ends = {lab: b for a, b, lab in sections}
    for start, lab in cues:
        if lab not in ("Intro", "Outro"):
            continue
        room = (ends.get(lab, dur) if lab == "Intro" else dur) - start
        if len(tempo) == 1:
            bar = 60 * beats / tempo[0][1]
            n = 8 if room >= 8 * bar - 0.05 else 4 if room >= 4 * bar - 0.05 else 0
            end = start + n * bar
        else:
            i = next((i for i, d in enumerate(downbeats) if d >= start - 0.05), None)
            n = next((n for n in (8, 4) if i is not None and i + n < len(downbeats) and downbeats[i + n] - start <= room + 0.05), 0)
            end = downbeats[i + n] if n else start
        if n:
            out.append([round(start, 3), round(end, 3), f"{lab} loop"])
    return out
