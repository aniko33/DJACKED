"""Where a track lives on disk: label "artists - title" and <out>/<playlist>/<label>.<ext>."""
from pathlib import Path

from .config import FORMATS, PITCHES
from .util import safe


def track_label(t):
    """"Artist1, Artist2 - Title": shown everywhere and used as the file name."""
    return f"{', '.join(t['artists'])} - {t['name']}"


def track_base(out_root, t):
    """Download path without extension: <out>/<playlist>/<artists - title>."""
    return out_root / safe(t["playlist"]) / safe(track_label(t))


def track_file(out_root, t):
    """The downloaded file of a track in any format, or None."""
    base = track_base(Path(out_root), t)
    return next((f for ext in FORMATS if (f := Path(f"{base}.{ext}")).exists()), None)


def best_key(t, a=None):
    """Spotify's key; else the key found in the audio by the analysis (exact 17/24 vs Spotify, ReccoBeats ~1/2);
    else ReccoBeats' guess. "" if none."""
    if t["key"] and not t.get("key_estimated"):
        return t["key"]
    if (a or {}).get("key"):
        pitch, mode = a["key"]
        return PITCHES[pitch] + ("" if mode else "m")
    return t["key"] or ""
