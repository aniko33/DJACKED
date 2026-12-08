"""Serato crates for djacked's playlists (opt-in: `analyze --serato-crates`, the "serato crates" setting, `C` copies).

A crate is `_Serato_/Subcrates/<name>.crate`, subcrates joined with "%%" in the name. The file is a list of fields:
4-character tag, big-endian u32 length, payload; text is UTF-16BE, "o…" fields hold other fields. Track paths are
relative to the root of the drive the `_Serato_` folder is on, "/"-separated, without a drive letter: on an external
drive `<drive>/_Serato_`, for the system disk Serato's home library `~/Music/_Serato_` (paths relative to "/" or C:\\).
Layout and path rule from serato-tools / seratopy; tests read the crates back with serato-tools.

Only `djacked%%*.crate` files are written, and only where Serato already keeps a library (a `_Serato_` folder):
Serato's database and the other crates are never touched. Close Serato first: it saves its library over the folder
when it quits. Not yet opened in Serato itself."""
import os
import struct
from pathlib import Path

from .util import safe

CRATE_VERSION = "1.0/Serato ScratchLive Crate"
COLUMNS = ("song", "playCount", "artist", "bpm", "key", "album", "length", "comment", "added")  # Serato's defaults
PARENT = "djacked"


def field(tag, payload):
    return tag.encode("ascii") + struct.pack(">I", len(payload)) + payload


def text(value):
    return value.encode("utf-16-be")


def crate_bytes(relpaths):
    """A crate holding these drive-relative track paths, with the sort and columns Serato gives a new crate."""
    out = field("vrsn", text(CRATE_VERSION))
    out += field("osrt", field("tvcn", text("key")) + field("brev", b"\x00"))
    for col in COLUMNS:
        out += field("ovct", field("tvcn", text(col)) + field("tvcw", text("0")))
    for p in relpaths:
        out += field("otrk", field("ptrk", text(p)))
    return out


def mount_root(path):
    """The mount point (drive root) a path is on."""
    p = Path(path).resolve()
    while not p.is_mount() and p.parent != p:
        p = p.parent
    return p


def serato_library(path):
    """(the _Serato_ folder whose crates should list files under path, the folder its track paths are relative to),
    or None when Serato keeps no library there. An external drive's own library wins over the home library."""
    root = mount_root(path)
    system = mount_root(Path.home())
    if root != system and (root / "_Serato_").is_dir():  # a stick / another drive (E:\, /Volumes/X, /media/me/X)
        return root / "_Serato_", root
    home = Path.home() / "Music" / "_Serato_"
    if home.is_dir():  # its paths are relative to the system drive's root (C:\ or /)
        return home, Path(Path.home().resolve().anchor)
    return None


def relpath(file, root, osp=os.path):
    """A track path as Serato stores it: relative to root, '/'-separated, no drive. osp: the os.path module of the
    system the path is from (ntpath / posixpath in tests; the real path is resolved first only with the native one)."""
    path = str(Path(file).resolve()) if osp is os.path else str(file)
    try:
        rel = osp.relpath(path, str(root))
    except ValueError:  # another drive than the home library's (Windows): Serato just drops the drive letter
        rel = osp.splitdrive(path)[1]
    if rel.startswith(".."):  # outside root (a symlinked folder…): the path without its drive, like Serato
        rel = osp.splitdrive(path)[1]
    return rel.replace(osp.sep, "/").lstrip("/")


def write_crates(groups, library=None):
    """{playlist name: [song paths]} -> djacked%%<playlist>.crate in the Serato library for those files (or the given
    (serato folder, track root)). Returns the written paths; [] where Serato keeps no library."""
    out = []
    for name, songs in groups.items():
        if not songs:
            continue
        lib = library or serato_library(songs[0])
        if lib is None:
            continue
        serato_dir, root = lib
        crate = serato_dir / "Subcrates" / f"{PARENT}%%{safe(name).replace('%%', '%')}.crate"
        crate.parent.mkdir(parents=True, exist_ok=True)
        tmp = crate.with_name(crate.name + ".part")
        tmp.write_bytes(crate_bytes(relpath(s, root) for s in songs))
        tmp.replace(crate)
        out.append(crate)
    return out
