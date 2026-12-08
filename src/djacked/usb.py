"""USB Manager: find external drives, and the playlists + songs on a drive or any folder.

A "playlist" is an M3U/M3U8 file or a folder with audio files in it (how DJ USBs are usually laid out, and how
djacked's own downloads folder is). rekordbox's own USB export database (PIONEER/rekordbox/export.pdb) isn't read."""
import os
import re
import shutil
import string
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import mutagen

from .config import CAMELOT, FORMATS, PITCHES
from .library import track_from_file

AUDIO = {f".{x}" for x in FORMATS} | {".ogg", ".aac", ".alac", ".aif"}
SKIP = {"PIONEER", "System Volume Information", "$RECYCLE.BIN", "Engine Library", "_Serato_", "Serato"}
MAX_DEPTH = 6  # deep enough for Artist/Album/... trees, shallow enough not to crawl a whole disk


def drives():
    """Mounted external drives: [(label, path, 'free / total')], best effort per OS."""
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        k.SetErrorMode(1)  # SEM_FAILCRITICALERRORS: an empty card reader must not pop up "insert a disk"
        system, mask = os.environ.get("SystemDrive", "C:")[0].upper(), k.GetLogicalDrives()
        # 2 = removable (USB sticks, SD cards), 3 = fixed (USB hard disks / SSDs); the Windows disk is skipped
        roots = [Path(f"{c}:\\") for i, c in enumerate(string.ascii_uppercase)
                 if mask >> i & 1 and c != system and k.GetDriveTypeW(f"{c}:\\") in (2, 3)]
    elif sys.platform == "darwin":
        roots = [p for p in Path("/Volumes").glob("*") if not p.is_symlink()]  # the boot disk is a symlink there
    else:
        user = os.environ.get("USER", "")
        roots = [p for base in (f"/run/media/{user}", f"/media/{user}", "/media", "/mnt") for p in Path(base).glob("*")
                 if p.is_dir() and p.name != user and os.path.ismount(p)]
    out = []
    for p in roots:
        try:
            u = shutil.disk_usage(p)
        except OSError:  # card reader without a card, unreadable mount
            continue
        out.append((volume_label(p) if sys.platform == "win32" else p.name, p,f"{u.free / 1e9:.1f} / {u.total / 1e9:.1f} GB free"))
    return out


def volume_label(root):
    """Windows: 'KINGSTON (E:)', like Explorer shows it."""
    import ctypes
    buf = ctypes.create_unicode_buffer(261)
    ctypes.windll.kernel32.GetVolumeInformationW(str(root), buf, 261, None, None, None, None, 0)
    return f"{buf.value or 'drive'} ({str(root)[:2]})"


def read_m3u(path):
    """Songs of an M3U/M3U8 playlist that exist (relative entries are relative to the playlist; file:// URLs too)."""
    songs = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("file://"):
            line = url2pathname(urlparse(line).path)
        f = Path(line.replace("\\", "/"))  # playlists written on Windows
        f = f if f.is_absolute() else Path(path).parent / f
        if f.suffix.lower() in AUDIO and f.is_file():
            songs.append(f)
    return songs


def scan(root):
    """Playlists under root: ([(name, [song paths], folder or M3U path)], rekordbox export found).
    First entry = every song (path None)."""
    root = Path(root)
    folders, m3us = {}, []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        depth = len(here.relative_to(root).parts)
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP and depth < MAX_DEPTH)
        for name in sorted(filenames):
            f = here / name
            if name.startswith("."):  # macOS "._" resource files
                continue
            if f.suffix.lower() in AUDIO:
                folders.setdefault(here, []).append(f)
            elif f.suffix.lower() in (".m3u", ".m3u8"):
                m3us.append(f)
    lists = [(f"▤ {m.stem}", read_m3u(m), m) for m in m3us]
    lists += [(str(d.relative_to(root)) if d != root else "(top folder)", songs, d) for d, songs in folders.items()]
    every = sorted({s for _, songs, _ in lists for s in songs})
    return [("★ all songs", every, None)] + lists, (root / "PIONEER" / "rekordbox" / "export.pdb").exists()


def tree(lists, root):
    """The playlists of scan() as a folder tree: {"name", "index" (into lists), "children": {name: node}}.
    M3U files sit in their folder. A folder with no music of its own gets an entry appended to lists
    with every song below it, so each node shows something. The root's index = its own songs ("(top folder)")."""
    root = Path(root)
    top = {"name": "", "index": None, "children": {}}

    def node(parts):
        n = top
        for p in parts:
            n = n["children"].setdefault(p, {"name": p, "index": None, "children": {}})
        return n
    for i, (name, _, where) in enumerate(list(lists)):
        if where is None:  # ★ all songs: shown on its own, above the tree
            continue
        rel = where.relative_to(root).parts
        if where.is_file():  # M3U
            node(rel[:-1])["children"][name] = {"name": name, "index": i, "children": {}}
        else:
            node(rel)["index"] = i

    def songs_below(n, parts):
        own = lists[n["index"]][1] if n["index"] is not None else []
        below = sorted({s for k, c in n["children"].items() for s in songs_below(c, parts + [k])} | set(own))
        if n["index"] is None and n is not top:
            lists.append(("/".join(parts), below, root.joinpath(*parts)))
            n["index"] = len(lists) - 1
        return below
    songs_below(top, [])
    return top


def write_m3u(path, songs):
    """Write an extended M3U8 playlist: [(song path, track dict)], paths relative to the playlist when possible
    (so it keeps working when the stick gets another drive letter / mount point), with / as separator."""
    path = Path(path)
    lines = ["#EXTM3U"]
    for f, t in songs:
        try:
            rel = Path(os.path.relpath(f, path.parent)).as_posix()
        except ValueError:  # another drive on Windows
            rel = str(f)
        lines += [f"#EXTINF:{round(t.get('duration') or 0)},{', '.join(t.get('artists') or [])} - {t.get('name', '')}", rel]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}


def camelot(key):
    """'Am' / 'F#' / 'Ebm' / 'A minor' / '8A' -> Camelot code, or ''."""
    key = key.strip()
    if re.fullmatch(r"\d{1,2}[AB]", key, re.I):
        return key.upper()
    m = re.fullmatch(r"([A-Ga-g][#b]?)\s*(m|min|minor|maj|major)?", key)
    if not m:
        return ""
    note = m[1][0].upper() + m[1][1:]
    note = FLATS.get(note, note)
    if note not in PITCHES:
        return ""
    return CAMELOT[0 if (m[2] or "").startswith("m") and not (m[2] or "").startswith("maj") else 1][PITCHES.index(note)]


def song_info(path):
    """Track dict for a song on a drive (tags, else the file name) + key, Camelot, format, Serato cues present."""
    t = track_from_file(Path(path))
    t["path"], t["fmt"], t["cues"] = str(path), Path(path).suffix[1:].lower(), False
    try:
        tags = mutagen.File(path).tags or {}
        keys = {str(k).upper() for k in tags.keys()}
        t["cues"] = any("SERATO MARKERS2" in k or "SERATO_MARKERS_V2" in k or "MARKERSV2" in k for k in keys)
        for k in ("TKEY", "INITIALKEY", "KEY", "----:COM.APPLE.ITUNES:INITIALKEY"):
            v = next((tags[x] for x in tags.keys() if str(x).upper() == k), None)
            if v:
                v = v.text[0] if hasattr(v, "text") else v[0]
                t["key"] = (bytes(v).decode(errors="replace") if isinstance(v, (bytes, bytearray)) else str(v)).strip()
                t["camelot"] = camelot(t["key"])
                break
    except Exception:  # unreadable tags: the file name is enough
        pass
    return t
