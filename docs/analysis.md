# Analysis, hot cues and export

All in `analysis.py` (no ML, librosa + scipy):

1. `decode`: ffmpeg → mono float32 at 22.05 kHz (ffmpeg resamples properly; half the memory of 44.1 kHz stereo).
2. `structure`, grid: `best_tempo` scores tempos against the **kick** (<150 Hz spectral flux), not against the beat tracker's beats (the tracker bends its beats toward its own first guess, so a correct Spotify BPM always lost: 1 in 5 grids drifted). Candidates = tracker tempo and Spotify BPM × {1, 2, ½, 1.5, ⅔} within 70–180, each fine-tuned ±2 % to 0.002 BPM by the Fourier magnitude of the kick envelope at that tempo; its angle gives the phase. `on_beat` then checks per 20 s that ≥30 % of kick energy is within 8 % of a beat (chance ≈16 %) in ≥85 % of windows → constant grid, phase moved onto the kick attack by `snap_phase` (low-pass 120 Hz, 3 ms envelope, searched only ±¼ beat so it can't flip to the off-beat bass). Otherwise (no four-on-the-floor kick, tempo changes) the old path: tracked beats, gaps filled. The downbeat is the beat phase with the strongest kick.
   Checked on 29 house tracks: the grid is within 35 ms of the kick attack on 26 (was 9: the old one was often half a beat off), and the 6 wrong BPMs / multi-piece grids from the code review are fixed.
   Key: `detect_key` = Krumhansl-Kessler profiles on the mean `chroma_stft` (17/24 exact vs Spotify on a pop playlist; `chroma_cqt` and other profiles were not better). `tuning=0.0` is required: librosa's tuning estimate (piptrack) segfaults in numba here.
3. Sections: bar-synchronous chroma + MFCC → agglomerative segmentation, snapped to 4-bar phrases (≥4 bars). Labels: first = Intro, last = Outro, loudest repeating group = Chorus, a one-off at 40–85 % = Bridge, the rest = Vocal (verse-like; not voice detection).
4. Export grid: a constant grid gives one tempo marker. A dynamic grid goes through `tempo_markers` (piecewise fit over downbeats); if ≥85 % of the track is within 1 % of one tempo, a single constant marker is exported and cues are snapped to it.
5. Hot cues: first downbeat of each section, at most 8 (first 7 + Outro).

## rekordbox.xml

`rekordbox.write_rekordbox`: one `TRACK` per analysed file with
- `TEMPO` markers (`Inizio`, `Bpm`, `Metro`, `Battito`)
- `POSITION_MARK` hot cues `Num` 0–7, coloured by section, plus a memory cue (`Num=-1`) at each
- `PLAYLISTS` › `djacked` folder › one playlist per download folder.

DJUCED 6.3.2+ imports the same file.

## Local DJ features (`estimate_features`)

When ReccoBeats has no data for a track, the analysis estimates all six features from the same spectrogram. They are stored in `analysis["features"]` and shown grey italic in the Analyzer:

- **energy**: loudness (RMS dB of non-silent frames), low dynamic range (compression) and spectral flatness (noisy, bright mixes)
- **danceability**: beat regularity (onset autocorrelation peak at 70–180 BPM lags), closeness to ~122 BPM and the share of bass under 150 Hz
- **valence**: major mode, tempo and brightness (spectral centroid)
- **acousticness**: weak onsets, tonal spectrum (low flatness) and steady zero-crossing rate; the result is raised to the 5th power, because most produced music sits near 0
- **liveness**: dynamic range only. The "dynamic grid" flag isn't used, because the beat tracker also sets it on steady house tracks.
- **speechiness**: in the speech band (300–3400 Hz), the share of quiet frames per second (pauses) and loudness modulation at syllable rate (3–6 Hz)

Calibration on 18 house tracks with ReccoBeats values gave correlations of energy 0.76, acousticness 0.78 and danceability about 0.3. Valence, liveness and speechiness hardly vary in that set, so they were checked only on synthetic signals: speech vs pad gives 0.89 vs 0.03, major vs minor 0.85 vs 0.53, very dynamic vs flat 0.27 vs 0.05. Recalibrate on more genres before trusting them outside house.
