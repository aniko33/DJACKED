"""Every export in one go: rekordbox.xml (rekordbox + DJUCED), collection.nml (Traktor) next to it, and an M3U8
playlist in each playlist folder (any player, Engine DJ / Serato / VirtualDJ import M3U)."""
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath, PureWindowsPath

from .config import PITCHES
from .library import folder
from .profile import PROFILE, write_profile
from .rekordbox import _x, write_rekordbox
from .serato import write_crates
from .tracks import best_key
from .usb import write_m3u
from .util import safe


EXPORTS = {"rekordbox": "rekordbox.xml · rekordbox, DJUCED", "traktor": "collection.nml · Traktor",
           "m3u": ".m3u8 in every playlist folder · any player", "serato": "Serato crates · where Serato keeps a library",
           "profile": "DJACKED profile · analyses + settings for another computer"}
DEFAULT_EXPORTS = ["rekordbox", "traktor", "m3u"]


def chosen_exports(cfg):
    """The exports picked last time (settings 'exports'), else the default (+ Serato crates if that setting is on)."""
    return [k for k in cfg.get("exports") or DEFAULT_EXPORTS + ["serato"] * bool(cfg.get("serato")) if k in EXPORTS]


def export_all(lib, out_root, xml_path, what=DEFAULT_EXPORTS, win=None):
    """Write the chosen EXPORTS: rekordbox.xml at xml_path, collection.nml and djacked-profile.json beside it,
    <playlist>/<playlist>.m3u8 under out_root, a Serato crate per playlist where Serato keeps a library.
    win = out_root's Windows path (util.windows_root) when the XML / NML go to a Windows PC. Returns the written paths."""
    out_root, xml_path, written = Path(out_root), Path(xml_path), []
    xml_path.parent.mkdir(parents=True, exist_ok=True)
    if "rekordbox" in what:
        write_rekordbox(lib, out_root, xml_path, win)
        written.append(xml_path)
    if "traktor" in what:
        write_nml(lib, out_root, xml_path.with_name("collection.nml"), win)
        written.append(xml_path.with_name("collection.nml"))
    if "m3u" in what:
        written += write_m3us(lib, out_root)
    if "serato" in what:
        written += write_crates(playlist_groups(lib, out_root))
    if "profile" in what:
        written.append(write_profile(lib, xml_path.with_name(PROFILE)))
    return written


def summary(written):
    """'rekordbox.xml + collection.nml + 3 .m3u8 + …' for the export messages."""
    names = {w.name for w in written}
    parts = [n for n in ("rekordbox.xml", "collection.nml") if n in names]
    parts += [f"{c} {s}" for s, c in ((".m3u8", sum(w.suffix == ".m3u8" for w in written)),
                                      ("Serato crates", sum(w.suffix == ".crate" for w in written))) if c]
    return " + ".join(parts + (["DJACKED profile"] if PROFILE in names else [])) or "nothing"


def playlist_groups(lib, out_root):
    """{playlist folder: [song paths]} for the folders djacked downloaded into (tracks with a Spotify id)."""
    groups = {}
    for key, e in sorted(lib.items()):
        groups.setdefault(folder(key), []).append((Path(out_root) / key, e["track"]))
    return {(name.replace("/", "-") or Path(out_root).resolve().name): [f for f, _ in songs]  # full path: 2024/Set ≠ 2025/Set
            for name, songs in groups.items() if any(t.get("id") for _, t in songs)}


def write_m3us(lib, out_root):
    """One extended M3U8 per playlist folder, inside it, named after it (relative paths: the folder can move).
    Only folders djacked downloaded into (tracks with a Spotify id): analysing a stick sorted in Artist/Album
    folders must not drop a playlist into every album."""
    out_root, groups, written = Path(out_root), {}, []
    for key, e in sorted(lib.items()):
        groups.setdefault(folder(key), []).append((out_root / key, e["track"]))
    for name, songs in groups.items():
        if not any(t.get("id") for _, t in songs):
            continue
        path = out_root / name / f"{safe(Path(name).name or out_root.resolve().name)}.m3u8"
        write_m3u(path, songs)
        written.append(path)
    return written


# --- Traktor (NML 19) ---
# Hot cues are CUE_V2 TYPE 0 with HOTCUE 0-7, the grid is a TYPE 4 marker (+ GRID BPM), loops are TYPE 5 with LEN.
# Traktor's MUSICAL_KEY: 0-11 = C..B major, 12-23 = Cm..Bm. Written from the NML files Traktor Pro 3 saves;
# not yet imported into Traktor itself.
NML_TYPES = {"cue": "0", "grid": "4", "loop": "5"}


def nml_location(path, platform=sys.platform):
    """(VOLUME, DIR, FILE) the way Traktor stores a path: DIR is '/:a/:b/:' with the volume taken off the front.
    A real Path is resolved first; a PureWindowsPath / PurePosixPath (tests of the other OS) is taken as it is."""
    if isinstance(path, str) or isinstance(path, Path):
        path = Path(path).resolve()
    if platform == "win32":
        p = PureWindowsPath(path)
        volume, parts = p.drive, p.parts[1:-1]
    elif platform == "darwin" and path.parts[1:2] == ("Volumes",):
        volume, parts = path.parts[2], path.parts[3:-1]
    else:  # macOS boot disk / Linux (Traktor doesn't run there, but the file stays valid)
        volume, parts = ("Macintosh HD" if platform == "darwin" else ""), path.parts[1:-1]
    return volume, "/:" + "".join(f"{p}/:" for p in parts), path.name


def nml_key(t, a):
    """Traktor MUSICAL_KEY value from the best key ('Am' -> 21), or None."""
    k = best_key(t, a)
    if not k:
        return None
    minor, note = k.endswith("m"), k.rstrip("m")
    return PITCHES.index(note) + 12 * minor if note in PITCHES else None


def write_nml(lib, out_root, path, win=None):
    """Traktor collection: every track with grid, hot cues, loops, key and a 'djacked' playlist per folder."""
    root = ET.Element("NML", VERSION="19")
    ET.SubElement(root, "HEAD", COMPANY="www.native-instruments.com", PROGRAM="Traktor")
    ET.SubElement(root, "MUSICFOLDERS")
    col = ET.SubElement(root, "COLLECTION", ENTRIES=str(len(lib)))
    playlists = {}
    for key, e in sorted(lib.items()):
        t, a, f = e["track"], e["analysis"] or {}, Path(out_root) / key
        volume, dir_, file = nml_location(win.joinpath(*PurePosixPath(key).parts), "win32") if win else nml_location(f)
        entry = ET.SubElement(col, "ENTRY", TITLE=_x(t["name"]), ARTIST=_x(", ".join(t["artists"])))
        ET.SubElement(entry, "LOCATION", DIR=_x(dir_), FILE=_x(file), VOLUME=volume, VOLUMEID=volume)
        ET.SubElement(entry, "ALBUM", TITLE=_x(t["album"]))
        info = {"PLAYTIME": str(round(a.get("duration") or t["duration"] or 0)), "KEY": best_key(t, a),
                "RELEASE_DATE": (t["date"] or "").replace("-", "/"), "FILESIZE": str(f.stat().st_size // 1024)}
        ET.SubElement(entry, "INFO", **{k: v for k, v in info.items() if v})
        bpm = a.get("bpm") or t["bpm"]
        if bpm:
            ET.SubElement(entry, "TEMPO", BPM=f"{bpm:.6f}", BPM_QUALITY="100.000000")
        if (mk := nml_key(t, a)) is not None:
            ET.SubElement(entry, "MUSICAL_KEY", VALUE=str(mk))
        if a.get("tempo"):  # Traktor has one tempo per track: first marker, the track's (main) BPM
            start, first_bpm = a["tempo"][0]
            grid = ET.SubElement(entry, "CUE_V2", NAME="AutoGrid", DISPL_ORDER="0", TYPE=NML_TYPES["grid"],
                                 START=f"{start * 1000:.6f}", LEN="0.000000", REPEATS="-1", HOTCUE="-1")
            ET.SubElement(grid, "GRID", BPM=f"{first_bpm:.6f}")  # the grid starts on the first piece
        for n, (start, lab) in enumerate(a.get("cues", [])):
            ET.SubElement(entry, "CUE_V2", NAME=lab, DISPL_ORDER="0", TYPE=NML_TYPES["cue"], START=f"{start * 1000:.6f}",
                          LEN="0.000000", REPEATS="-1", HOTCUE=str(n))
        for start, end, lab in a.get("loops", []):
            ET.SubElement(entry, "CUE_V2", NAME=lab, DISPL_ORDER="0", TYPE=NML_TYPES["loop"], START=f"{start * 1000:.6f}",
                          LEN=f"{(end - start) * 1000:.6f}", REPEATS="-1", HOTCUE="-1")
        playlists.setdefault(t.get("playlist") or "djacked", []).append(volume + dir_ + file)
    ET.SubElement(root, "SETS", ENTRIES="0")
    nodes = ET.SubElement(ET.SubElement(ET.SubElement(root, "PLAYLISTS"), "NODE", TYPE="FOLDER", NAME="$ROOT"),
                          "SUBNODES", COUNT="1")
    sub = ET.SubElement(ET.SubElement(nodes, "NODE", TYPE="FOLDER", NAME="djacked"), "SUBNODES", COUNT=str(len(playlists)))
    for name, keys in sorted(playlists.items()):
        pl = ET.SubElement(ET.SubElement(sub, "NODE", TYPE="PLAYLIST", NAME=_x(name)), "PLAYLIST", ENTRIES=str(len(keys)),
                           TYPE="LIST", UUID=uuid.uuid5(uuid.NAMESPACE_URL, "djacked:" + name).hex)
        for k in keys:
            ET.SubElement(ET.SubElement(pl, "ENTRY"), "PRIMARYKEY", TYPE="TRACK", KEY=_x(k))
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)
