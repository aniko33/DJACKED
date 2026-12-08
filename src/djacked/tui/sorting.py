"""Table sorting (any column, unknown values last) and harmonic-mixing match, shared by every tab."""
import re

from ..config import FEATURES
from .theme import cam_cell


FEATURE_KEYS = {short: name for name, short in FEATURES}



def sort_value(col, t, a=None, extra=None):
    """Sort value of one column for a track (+ its analysis, + table-only columns in extra); None = unknown (listed last)."""
    if extra and col in extra:
        return extra[col]
    if col == "bpm":
        return (a or {}).get("bpm") or t["bpm"]
    if col in ("key", "cam"):  # Camelot wheel order 1A 1B 2A …, so neighbours on the wheel sit together
        m = re.match(r"(\d+)([AB])$", getattr(cam_cell(t, a), "plain", ""))
        return (int(m[1]), m[2]) if m else None
    if col == "time":
        return t["duration"] or None
    if col in FEATURE_KEYS:  # ReccoBeats, else the analysis' estimate (same as the cell shows)
        v = (t.get("features") or {}).get(FEATURE_KEYS[col])
        return v if v is not None else ((a or {}).get("features") or {}).get(FEATURE_KEYS[col])
    if col in ("title", "artist"):
        return (t["name"] if col == "title" else ", ".join(t["artists"])).casefold() or None
    if col in ("pl", "playlist"):
        return (t.get("playlist") or "").casefold() or None
    if col == "cues":
        return len(a["cues"]) if a and a.get("cues") else None
    return None


def camelot_match(a, b):
    """Camelot keys (number, letter) that mix: same number (incl. relative major/minor) or ±1 with the same letter."""
    return a[0] == b[0] or (a[1] == b[1] and (a[0] - b[0]) % 12 in (1, 11))


def sort_rows(items, col, reverse, track):
    """items sorted by column col (track(item) -> (t, a, extra)); stable, unknown values last in both directions."""
    vals = [(sort_value(col, *track(x)), x) for x in items]
    known = sorted((p for p in vals if p[0] is not None), key=lambda p: p[0], reverse=reverse)
    return [x for _, x in known] + [x for v, x in vals if v is None]
