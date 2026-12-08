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


# --- filter (ctrl+f, or / in vim mode): one line of words, all must match ---
FILTER_HELP = ("words match title / artist / album · bpm:120-128 · key:8A,9A or key:Am · key:8A~ = mixes with 8A · "
               "new = not on disk (Downloader) / not analysed (Analyzer, USB) · cues / nocues")


def parse_filter(text):
    """'daft bpm:120-128 key:8A~ new' -> {"words", "bpm": (lo, hi), "keys": {(n, L)}, "new", "cues"}; None when empty.
    Raises ValueError with a short reason for a malformed bpm: / key: term."""
    spec = {"words": [], "bpm": None, "keys": None, "new": False, "cues": None}
    for term in (text or "").split():
        low = term.casefold()
        if low.startswith("bpm:"):
            m = re.fullmatch(r"bpm:(\d+(?:\.\d+)?)(?:-(\d+(?:\.\d+)?))?", low)
            if not m:
                raise ValueError(f"{term}: write bpm:124 or bpm:120-128")
            lo = float(m[1])
            hi = float(m[2]) if m[2] else lo + 0.999
            spec["bpm"] = (min(lo, hi), max(lo, hi))
        elif low.startswith("key:"):
            keys = set()
            for k in term[4:].split(","):
                near = k.endswith("~")
                code = camelot_code(k.rstrip("~"))
                if not code:
                    raise ValueError(f"{k}: write a Camelot key (8A) or a key (Am, F#)")
                keys |= {c for c in ALL_CAMELOT if camelot_match(code, c)} if near else {code}
            spec["keys"] = keys
        elif low in ("new", "todo"):
            spec["new"] = True
        elif low in ("cues", "nocues"):
            spec["cues"] = low == "cues"
        else:
            spec["words"].append(low)
    return spec if (spec["words"] or spec["bpm"] or spec["keys"] or spec["new"] or spec["cues"] is not None) else None


ALL_CAMELOT = [(n, x) for n in range(1, 13) for x in "AB"]


def camelot_code(key):
    """'8a' / 'Am' / 'F#' / 'Ebm' -> (8, 'A'), or None."""
    from ..usb import camelot
    m = re.fullmatch(r"(\d{1,2})([AB])", camelot(key) or "", re.I)
    return (int(m[1]), m[2].upper()) if m and 1 <= int(m[1]) <= 12 else None


def matches(spec, t, a=None, new=False, cues=None):
    """Does the track (+ analysis) pass the filter? new = it still needs doing in this tab; cues = it has hot cues
    (None: decided by the analysis)."""
    if spec is None:
        return True
    text = " ".join([t["name"], *t["artists"], t.get("album") or "", t.get("playlist") or ""]).casefold()
    if any(w not in text for w in spec["words"]):
        return False
    if spec["bpm"]:
        bpm = sort_value("bpm", t, a)
        if not bpm or not spec["bpm"][0] <= bpm <= spec["bpm"][1]:
            return False
    if spec["keys"] is not None and sort_value("cam", t, a) not in spec["keys"]:
        return False
    if spec["new"] and not new:
        return False
    if spec["cues"] is not None:
        has = bool(a and a.get("cues")) if cues is None else cues
        if has != spec["cues"]:
            return False
    return True
