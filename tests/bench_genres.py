"""Synthetic genre bench for the analysis (slow, not collected by pytest). Run: uv run python tests/bench_genres.py

Each track has a known tempo, key and 8-bar sections; the bench runs `structure()` with the right Spotify BPM,
a wrong one (+-4 %) and none (local files), and reports BPM, grid type, key and section starts. It can't replace
real music, but it catches regressions in the grid/tempo logic on patterns DJ libraries are full of."""
import sys

import numpy as np

SR = 22050


def tone(freq, dur, amp):
    t = np.arange(int(SR * dur)) / SR
    return amp * sum(np.sin(2 * np.pi * freq * h * t) / h for h in (1, 2, 3)) * np.minimum(1, t * 30) * np.exp(-t * 1.5)


def kick(amp=0.9):
    t = np.arange(int(SR * 0.18)) / SR
    return amp * np.sin(2 * np.pi * np.cumsum(150 * np.exp(-t * 40) + 45) / SR) * np.exp(-t * 18)


def noise(dur, amp, decay, seed):
    t = np.arange(int(SR * dur)) / SR
    return amp * np.random.default_rng(seed).standard_normal(len(t)) * np.exp(-t * decay)


def put(y, sig, at):
    i = int(at * SR)
    if i < len(y):
        y[i:i + len(sig)] += sig[:len(y) - i]


A_MINOR = [220.0, 174.61, 130.81 * 2, 196.0]  # A F C G roots (one per bar)


def track(bpm, pattern, bars=48, sparse_intro=True, swing=0.0, seed=0):
    """pattern: 'four' (house/techno), 'hiphop' (kick 1 & 3+, snare 2 & 4), 'dnb' (two-step break), 'pop' (kick 1 & 3)."""
    beat = 60 / bpm
    y = np.zeros(int(SR * (bars * 4 * beat + 1)))
    for b in range(bars):
        t0, part = b * 4 * beat, b // 8
        quiet = sparse_intro and (part == 0 or b >= bars - 8)
        put(y, tone(A_MINOR[b % 4], 4 * beat, 0.12 if quiet else 0.22), t0)
        put(y, tone(A_MINOR[b % 4] * 1.5, 4 * beat, 0.08), t0)  # fifth: E over A etc.
        if quiet and b % 2:
            continue
        if pattern == "four":
            hits, snares = [0, 1, 2, 3], []
        elif pattern == "hiphop":
            hits, snares = [0, 2.5], [1, 3]
        elif pattern == "dnb":
            hits, snares = [0, 2.5], [1, 3]
        else:
            hits, snares = [0, 2], [1, 3]
        for h in hits:
            put(y, kick(), t0 + h * beat)
        for s in snares:
            put(y, noise(0.15, 0.45, 25, seed + b), t0 + s * beat)
        if not quiet:
            for e in range(8):
                put(y, noise(0.04, 0.12, 90, seed + e), t0 + (e + (swing if e % 2 else 0)) * beat / 2)
    return (y / np.abs(y).max() * 0.9).astype(np.float32)


def structured(bpm=124.0, seed=1):
    """House with a real arrangement, 8-bar parts: intro (sparse kick) | main | main | breakdown (no drums,
    pads) | drop (full + lead) | drop | outro. Ground truth for the labels: see STRUCTURE."""
    beat = 60 / bpm
    parts = ["intro", "main", "main", "breakdown", "drop", "drop", "outro"]
    y = np.zeros(int(SR * (len(parts) * 8 * 4 * beat + 1)))
    for b in range(len(parts) * 8):
        t0, part = b * 4 * beat, parts[b // 8]
        put(y, tone(A_MINOR[b % 4], 4 * beat, 0.3 if part == "breakdown" else 0.18), t0)
        if part == "breakdown":
            continue
        for h in range(4) if part != "intro" or b % 2 == 0 else ():
            put(y, kick(), t0 + h * beat)
        if part in ("main", "drop"):
            for e in range(4):
                put(y, noise(0.04, 0.12, 90, seed + e), t0 + e * beat + beat / 2)
        if part == "drop":
            for e in range(8):
                put(y, tone(A_MINOR[b % 4] * 2, beat / 2, 0.15), t0 + e * beat / 2)
    return (y / np.abs(y).max() * 0.9).astype(np.float32)


STRUCTURE = [(0, "Intro"), (24, "Breakdown"), (32, "Drop"), (48, "Outro")]  # (bar, label) that must be found


CASES = [  # name, bpm, pattern, swing
    ("house 124 (sparse intro/outro)", 124.0, "four", 0.0),
    ("techno 132", 132.0, "four", 0.0),
    ("deep house 118", 118.0, "four", 0.0),
    ("hip-hop 92 (swing)", 92.0, "hiphop", 0.33),
    ("pop 100", 100.0, "pop", 0.0),
    ("dnb 174", 174.0, "dnb", 0.0),
]


KNOWN = {("dnb 174", "no hint")}  # known misses (see ROADMAP): reported, but they don't fail the bench


def octave_ok(found, bpm):
    return any(abs(found - bpm * m) < 0.3 for m in (1,))


if __name__ == "__main__":
    sys.path.insert(0, "src")
    from djacked.analysis import structure
    bad = bad_db = 0
    for name, bpm, pattern, swing in CASES:
        y = track(bpm, pattern, swing=swing)
        for label, hint in (("right hint", bpm), ("hint -4%", round(bpm * 0.96, 1)), ("no hint", None)):
            s = structure(y, hint)
            ok = octave_ok(s["bpm"] or 0, bpm)
            ok = ok and s["meter"] == 4  # every bench track is 4/4
            bar = 240 / bpm  # bars start at 0 s: the first downbeat must sit on a bar line
            off = (s["downbeats"][0] % bar) if len(s["downbeats"]) else bar / 2
            db_ok = min(off, bar - off) < 0.07 or (name, label) in KNOWN
            bad_db += not db_ok
            key = s["key"] == (9, 0) or s["key"] == (0, 1)  # A minor (or its relative C major)
            known = (name, label) in KNOWN
            bad += not ok and not known
            print(f"{name:<32} {label:<10} bpm {s['bpm'] or 0:7.2f} {'ok ' if ok else 'BAD'} "
                  f"{'(known) ' if known and not ok else ''}{'dynamic ' if s['dynamic'] else 'constant'} key {'ok' if key else s['key']} "
                  f"downbeat {'ok ' if db_ok else f'{off:.2f}s'} "
                  f"cues {' '.join(f'{lab[0]}{t:.0f}' for t, _, lab in s['sections'])}")
    s = structure(structured(), 124.0)
    bar = 240 / 124
    found = [(round(a / bar), lab) for a, _, lab in s["sections"]]
    miss = [x for x in STRUCTURE if x not in found]
    print(f"structured house: {found}  missing {miss or 'nothing'}")
    bad += bool(miss)
    print(f"\n{bad} wrong tempos / structures, {bad_db} downbeats off the bar line (known misses not counted)")
    sys.exit(1 if bad or bad_db else 0)
