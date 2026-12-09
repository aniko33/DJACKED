"""DJACKED profile (djacked-profile.json): the analyses of a download folder + the settings, to carry them to
another computer. Library keys are relative to the download folder, so the songs must sit in the same playlist
folders there. The Spotify login is never in it (it's a secret: log in again on the other computer)."""
import json
from pathlib import Path

import mutagen

from .library import update_library
from .util import save_settings, settings

PROFILE = "djacked-profile.json"
FORMAT = 1
LOCAL = {"out", "export"}  # this computer's folders: they mean nothing on another one


def write_profile(lib, path):
    """Write the library (analyses) + the settings without this computer's folders. Returns path."""
    path = Path(path)
    data = {"djacked_profile": FORMAT, "settings": {k: v for k, v in settings().items() if k not in LOCAL}, "library": lib}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    tmp.replace(path)
    return path


def read_profile(path):
    """The profile dict; ValueError if the file isn't one (or comes from a newer djacked)."""
    try:
        data = json.loads(Path(path).expanduser().read_text())
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"not a DJACKED profile: {path}") from e
    if not isinstance(data, dict) or not isinstance(data.get("djacked_profile"), int):
        raise ValueError(f"not a DJACKED profile: {path}")
    if data["djacked_profile"] > FORMAT:
        raise ValueError("this profile comes from a newer DJACKED: update first")
    return data


def same_file(f, a):
    """False when the analysed song and this file differ in length (same name, other download): its grid would be wrong."""
    try:
        length = mutagen.File(f).info.length
    except Exception:  # untaggable (webm) or unreadable: can't tell, trust the name
        return True
    return not (a and a.get("duration")) or abs(length - a["duration"]) <= 1.0


def import_profile(path, out_root, with_settings=True):
    """Merge a profile into out_root's library: an imported analysis is taken where this computer has none or an older
    one. Songs not in out_root, or of another length, are skipped. with_settings: also take its settings (this
    computer's folders stay). Returns {"taken", "kept", "missing", "different"} counts."""
    data, out_root, n = read_profile(path), Path(out_root).expanduser(), {"taken": 0, "kept": 0, "missing": 0, "different": 0}
    if not out_root.is_dir():
        raise ValueError(f"no download folder here yet: {out_root} (copy the songs first)")

    def merge(lib):
        for key, e in (data.get("library") or {}).items():
            f, theirs = out_root / key, (e or {}).get("analysis")
            if not f.is_file():
                n["missing"] += 1
            elif not same_file(f, theirs):
                n["different"] += 1
            elif key not in lib or (theirs and (theirs.get("version", 0) > ((lib[key] or {}).get("analysis") or {}).get("version", -1))):
                lib[key] = e
                n["taken"] += 1
            else:
                n["kept"] += 1
    update_library(out_root, merge)
    if with_settings:
        save_settings(settings() | {k: v for k, v in (data.get("settings") or {}).items() if k not in LOCAL})
    return n
