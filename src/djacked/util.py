"""Small helpers: file names, time format, download pause/stop control, the JSON cache, cue display."""
import json
import os
import re
import threading

from pathlib import Path, PureWindowsPath

from .config import CACHE, SECTION_COLORS, SETTINGS


class Stopped(Exception):
    """Raised inside the download when the user stops it."""


class Control:
    """Pause/resume/stop for a running download; checked between tracks and inside yt-dlp's progress hook."""
    def __init__(self):
        self.go, self.stopped = threading.Event(), False
        self.go.set()

    paused = property(lambda self: not self.go.is_set())

    def toggle_pause(self):
        """Pause or resume."""
        self.go.set() if self.paused else self.go.clear()

    def stop(self):
        """Stop for good (also wakes a paused download so it can end)."""
        self.stopped = True
        self.go.set()

    def checkpoint(self, *_):
        """Call often from download code: blocks while paused, raises Stopped after stop()."""
        self.go.wait()  # blocks here while paused
        if self.stopped:
            raise Stopped()


def safe(name):
    """A string usable as a file name on every OS (max 150 chars)."""
    name = re.sub(r'[\x00-\x1f\\/:*?"<>|]', "_", name)[:150].strip().rstrip(". ")  # Windows drops trailing dots/spaces
    if re.fullmatch(r"(CON|PRN|AUX|NUL|COM\d|LPT\d)(\..*)?", name, re.I):  # reserved device names on Windows
        name = "_" + name
    return name or "_"  # "", "." and ".." would escape or reuse the parent folder


def mmss(seconds):
    """Seconds -> "m:ss"."""
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def cache_get(name):
    """Cached JSON value from ~/.cache/djacked/<name>.json, or None."""
    try:
        return json.loads((CACHE / f"{name}.json").read_text())
    except (OSError, ValueError):
        return None


def cache_put(name, data):
    """Store a JSON value in the cache."""
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / f"{name}.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(CACHE / f"{name}.json")  # atomic: a crash never leaves half a cache file


def settings():
    """Saved defaults (format, out, export), or {} if none / unreadable."""
    try:
        return json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        return {}


def save_settings(data):
    """Write the defaults atomically."""
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(SETTINGS)


def xml_path(out):
    """Where rekordbox.xml goes: the export folder from the settings, else the download folder."""
    return Path(settings().get("export") or out).expanduser() / "rekordbox.xml"


def windows_root(out_root, target):
    """Where out_root sits on the Windows PC that imports the export (rekordbox.xml / collection.nml made elsewhere).
    'E:\\Music' = out_root is that folder; a bare 'E:' = out_root's place on its own drive (mount point -> E:\\), so a
    stick's folder keeps its path. '' = None: native paths. ValueError if target has no drive letter."""
    if not (target or "").strip():
        return None
    w = PureWindowsPath(target.strip())
    if not w.drive:
        raise ValueError(f"not a Windows path (needs a drive, e.g. E: or E:\\Music): {target}")
    if len(w.parts) > 1:
        return w
    p = m = Path(out_root).expanduser().resolve()
    while not os.path.ismount(m):
        m = m.parent
    return PureWindowsPath(w.drive + "\\", *p.relative_to(m).parts)


def cues_text(a):
    """Hot cues as Rich markup: 'A Intro 0:01  B Vocal 0:15 …' in section colours."""
    return "  ".join(f"[{SECTION_COLORS.get(lab, '#ffffff')}]{'ABCDEFGH'[n]} {lab} {mmss(t)}[/]"
                     for n, (t, lab) in enumerate(a["cues"])) if a and a["cues"] else "[dim]no beat found[/]"


def short(path):
    """A path as short as possible for titles: relative to the current folder, else with ~ for home."""
    path = Path(path).expanduser().resolve()
    for base, prefix in ((Path.cwd(), ""), (Path.home(), "~" + os.sep)):
        try:
            return prefix + str(path.relative_to(base)) if path != base else (prefix.rstrip(os.sep) or ".")
        except ValueError:
            continue
    return str(path)
