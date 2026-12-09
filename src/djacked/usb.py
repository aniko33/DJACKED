"""USB Manager: find external drives, and the playlists + songs on a drive or any folder.

A "playlist" is an M3U/M3U8 file or a folder with audio files in it (how DJ USBs are usually laid out, and how
djacked's own downloads folder is). rekordbox's own USB export database (PIONEER/rekordbox/export.pdb) isn't read."""
import os
import re
import shutil
import struct
import string
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import mutagen

from .config import CAMELOT, FORMATS, PITCHES
from .library import track_from_file
from .logs import log
from .rekordbox_pdb import pdb_playlists
from .util import safe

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
    """Songs of an M3U/M3U8 playlist that exist (relative entries are relative to the playlist; file:// URLs too).
    UTF-8, else the Windows code page (a legacy .m3u: reading it as UTF-8 lost every song with an accent)."""
    songs, raw = [], Path(path).read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    for line in text.lstrip("\ufeff").splitlines():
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


REKORDBOX_NODE = "◆ rekordbox"  # tree folder for the playlists of a rekordbox USB export (export.pdb)


def scan(root):
    """Playlists under root: ([(name, [song paths], folder, M3U path or rekordbox tree path)], rekordbox export
    found). First entry = every song (path None). rekordbox playlists sit under root/'◆ rekordbox'/<folders>
    (a path that doesn't exist on disk: it only places them in the tree)."""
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
    lists += [(d.relative_to(root).as_posix() if d != root else "(top folder)", songs, d) for d, songs in folders.items()]
    try:
        for folders, name, songs in pdb_playlists(root):  # rekordbox's own playlists (their files are in Contents/)
            parts = [p.replace("/", "-") or "_" for p in (*folders, name)]
            lists.append((f"◆ {parts[-1]}", songs, root.joinpath(REKORDBOX_NODE, *parts)))
    except (OSError, ValueError, struct.error) as e:
        log.warning("can't read the rekordbox export on %s: %s", root, e)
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


def append_m3u(path, songs):
    """Add [(song path, track dict)] to an existing M3U/M3U8, skipping songs already in it. The file's bytes stay as
    they are (a legacy .m3u in the Windows code page keeps its accents, CRLF stays CRLF): new lines are appended in
    its encoding and line ending. Extended playlists get #EXTINF lines, plain ones only paths. A song whose name
    can't be written in a legacy file's encoding is skipped. Returns how many were added."""
    path = Path(path)
    raw = path.read_bytes() if path.exists() else b""
    try:
        text, encoding = raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        text, encoding = raw.decode("cp1252", errors="replace"), "cp1252"
    have = {p.resolve() for p in read_m3u(path)} if raw else set()
    extended = text.lstrip("\ufeff").startswith("#EXTM3U") or not raw
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = [] if raw else ["#EXTM3U"]
    added = 0
    for f, t in songs:
        if Path(f).resolve() in have:
            continue
        try:
            rel = Path(os.path.relpath(f, path.parent)).as_posix()
        except ValueError:  # another drive on Windows
            rel = str(f)
        entry = ([f"#EXTINF:{round(t.get('duration') or 0)},{', '.join(t.get('artists') or [])} - {t.get('name', '')}"]
                 if extended else []) + [rel]
        try:
            newline.join(entry).encode(encoding)
        except UnicodeEncodeError:
            continue
        lines += entry
        have.add(Path(f).resolve())
        added += 1
    if added or not raw:
        sep = b"" if not raw or raw.endswith(b"\n") else newline.encode()
        path.write_bytes(raw + sep + (newline.join(lines) + newline).encode(encoding))
    return added


def copy_plan(songs, src_root, dest_root, playlist=None):
    """[(source, destination)]: the same place under dest_root as under src_root (djacked's <playlist>/ folders
    stay as they are), else dest_root/<playlist>/<file> for songs from elsewhere (M3U entries, other drives).
    Names are made valid on FAT32 / exFAT (djacked's own names already are, so they don't change)."""
    src_root, dest_root, plan = Path(src_root), Path(dest_root), []
    for s in songs:
        s = Path(s)
        try:
            rel = s.resolve().relative_to(src_root.resolve())
        except ValueError:
            rel = Path(safe(playlist or "djacked")) / s.name
        # every part valid on the stick: FAT32 / exFAT (what CDJs read) refuse : ? " * < > | that macOS / Linux allow
        parts = [safe(p) for p in rel.parts[:-1]] + [safe(rel.stem) + rel.suffix]
        plan.append((s, dest_root.joinpath(*parts)))
    return plan


def copy_songs(songs, src_root, dest_root, playlist=None, tracks=None, serato=False):
    """Copy songs to a drive/folder; yields (done, total, source, status) with status 'copied', 'same' (already
    there with the same size) or 'FAILED: why'. Analyses in src_root's djacked-library.json come along, and a
    playlist name also writes (or extends) dest_root/<playlist>.m3u8 with the copies; serato=True also writes a Serato
    crate of the copies when the drive has a Serato library. Raises OSError up front when
    the drive lacks the space. tracks: {source path: track dict} for the M3U lines."""
    from .library import library, update_library  # usb is imported by library
    plan = copy_plan(songs, src_root, dest_root, playlist)
    gone = {s for s, _ in plan if not s.is_file()}  # deleted / unplugged since the list was read: fail alone
    todo = {(s, d) for s, d in plan if s not in gone and not (d.exists() and d.stat().st_size == s.stat().st_size)}
    need = sum(s.stat().st_size for s, _ in todo)
    if need and need > shutil.disk_usage(dest_root).free:
        raise OSError(f"not enough space on {dest_root}: {need / 1e9:.2f} GB needed, "
                      f"{shutil.disk_usage(dest_root).free / 1e9:.2f} GB free")
    src_lib, copied = library(src_root) if (Path(src_root) / "djacked-library.json").exists() else {}, []
    for i, (s, d) in enumerate(plan, 1):
        if s in gone:
            yield i, len(plan), s, "FAILED: not found (deleted or moved since the list was read)"
            continue
        try:
            if (s, d) in todo:
                d.parent.mkdir(parents=True, exist_ok=True)
                tmp = d.with_name(d.name + ".part")
                shutil.copy2(s, tmp)
                tmp.replace(d)  # never a half-copied song on the stick
                status = "copied"
            else:
                status = "same"
            copied.append((s, d))
        except OSError as e:
            status = f"FAILED: {e}"
        yield i, len(plan), s, status
    carry = {}
    for s, d in copied:
        try:
            e = src_lib.get(s.resolve().relative_to(Path(src_root).resolve()).as_posix())
        except ValueError:
            e = None
        if e:
            carry[d.relative_to(dest_root).as_posix()] = e
    if carry:
        update_library(dest_root, lambda lib: lib.update(carry))
    if serato and copied:
        from .serato import write_crates
        groups = {}
        for _, d in copied:  # one crate per playlist; songs from djacked folders keep their folder's name
            groups.setdefault(playlist or d.parent.name, []).append(d)
        write_crates(groups)
    if playlist and copied:
        tracks = tracks or {}
        append_m3u(Path(dest_root) / f"{safe(playlist)}.m3u8",
                   [(d, tracks.get(str(s)) or track_from_file(d)) for s, d in copied])
