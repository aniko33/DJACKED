"""rekordbox XML export (DJUCED 6.3.2+ imports the same file): grid, hot + memory cues, playlists."""
import re
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath
from urllib.parse import quote

from .config import KINDS, SECTION_COLORS
from .tags import fields
from .tracks import best_key


def _x(s):
    """Text without the control characters XML 1.0 forbids (Spotify names can contain them)."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", s or "")


def location(f, key, win=None):
    """rekordbox Location URI of a song; win = out_root's Windows path (util.windows_root) for an export made elsewhere."""
    if win:
        return "file://localhost/" + quote(win.joinpath(*PurePosixPath(key).parts).as_posix(), safe="/:")
    return "file://localhost" + f.resolve().as_uri()[len("file://"):]  # /C:/… on Windows


def write_rekordbox(lib, out_root, path, win=None):
    """rekordbox XML: collection with beat grid (TEMPO) + hot cues and matching memory cues (POSITION_MARK), memory loops,
    one playlist per source playlist inside a 'djacked' folder."""
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="djacked", Version="1.0", Company="")
    col = ET.SubElement(root, "COLLECTION", Entries=str(len(lib)))
    playlists = {}
    for i, (key, e) in enumerate(sorted(lib.items()), 1):
        t, a, f = e["track"], e["analysis"] or {}, out_root / key
        tr = ET.SubElement(col, "TRACK", TrackID=str(i), Name=_x(t["name"]), Artist=_x(", ".join(t["artists"])),
                           Album=_x(t["album"]), Kind=KINDS.get(f.suffix[1:], "File"), Size=str(f.stat().st_size),
                           TotalTime=str(round(a.get("duration") or t["duration"])),  # the file's length, not Spotify's
                           Year=(t["date"] or "")[:4], AverageBpm=f"{a.get('bpm') or t['bpm'] or 0:.2f}",
                           Tonality=best_key(t, a), Comments=_x(fields(t).get("COMMENT", "")),
                           Location=location(f, key, win))
        for start, bpm in a.get("tempo", []):
            ET.SubElement(tr, "TEMPO", Inizio=f"{start:.3f}", Bpm=f"{bpm:.2f}", Metro=f"{a.get('meter') or 4}/4", Battito="1")
        for n, (start, lab) in enumerate(a.get("cues", [])):
            c = SECTION_COLORS.get(lab, "#ffffff")
            ET.SubElement(tr, "POSITION_MARK", Name=lab, Type="0", Start=f"{start:.3f}", Num=str(n),
                          Red=str(int(c[1:3], 16)), Green=str(int(c[3:5], 16)), Blue=str(int(c[5:7], 16)))
            ET.SubElement(tr, "POSITION_MARK", Name=lab, Type="0", Start=f"{start:.3f}", Num="-1")  # memory cue (CDJ)
        for start, end, lab in a.get("loops", []):  # memory loops (Type 4) for mixing in / out
            ET.SubElement(tr, "POSITION_MARK", Name=lab, Type="4", Start=f"{start:.3f}", End=f"{end:.3f}", Num="-1")
        playlists.setdefault(t.get("playlist") or "djacked", []).append(i)
    top = ET.SubElement(ET.SubElement(root, "PLAYLISTS"), "NODE", Type="0", Name="ROOT", Count="1")
    folder = ET.SubElement(top, "NODE", Type="0", Name="djacked", Count=str(len(playlists)))
    for name, ids in sorted(playlists.items()):
        node = ET.SubElement(folder, "NODE", Name=_x(name), Type="1", KeyType="0", Entries=str(len(ids)))
        for i in ids:
            ET.SubElement(node, "TRACK", Key=str(i))
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)
