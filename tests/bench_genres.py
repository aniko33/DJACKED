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


CASES = [  # name, bpm, pattern, swing
    ("house 124 (sparse intro/outro)", 124.0, "four", 0.0),
    ("techno 132", 132.0, "four", 0.0),
    ("deep house 118", 118.0, "four", 0.0),
    ("hip-hop 92 (swing)", 92.0, "hiphop", 0.33),
    ("pop 100", 100.0, "pop", 0.0),
    ("dnb 174", 174.0, "dnb", 0.0),
]


def octave_ok(found, bpm):
    return any(abs(found - bpm * m) < 0.3 for m in (1,))


if __name__ == "__main__":
    sys.path.insert(0, "src")
    from djacked.analysis import structure
    bad = 0
    for name, bpm, pattern, swing in CASES:
        y = track(bpm, pattern, swing=swing)
        for label, hint in (("right hint", bpm), ("hint -4%", round(bpm * 0.96, 1)), ("no hint", None)):
            s = structure(y, hint)
            ok = octave_ok(s["bpm"] or 0, bpm)
            key = s["key"] == (9, 0) or s["key"] == (0, 1)  # A minor (or its relative C major)
            bad += not ok
            print(f"{name:<32} {label:<10} bpm {s['bpm'] or 0:7.2f} {'ok ' if ok else 'BAD'} "
                  f"{'dynamic ' if s['dynamic'] else 'constant'} key {'ok' if key else s['key']}  "
                  f"cues {' '.join(f'{lab[0]}{t:.0f}' for t, _, lab in s['sections'])}")
    print(f"\n{bad} wrong tempos")
    sys.exit(1 if bad else 0)
