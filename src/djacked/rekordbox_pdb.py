"""Read the playlists of a rekordbox USB export (PIONEER/rekordbox/export.pdb), read-only and dependency-free.

The file is a DeviceSQL database. Layout from Deep Symmetry's crate-digger notes (rekordbox_pdb.ksy) and
rekordcrate: little-endian; a file header lists one (type, first page, last page) per table; each table is a
chain of fixed-size pages; a data page has a 40-byte header, a heap of rows from offset 40, and at the page end
groups of up to 16 row offsets (2 bytes each) with a 16-bit "row present" mask; flag 0x40 marks index pages. Only three tables are needed:
tracks (file path, title), playlist_tree (names, folders) and playlist_entries (track order per playlist).
Checked against real exports from rekordcrate's test data (rekordbox 6)."""
import struct
from pathlib import Path

TRACKS, PLAYLIST_TREE, PLAYLIST_ENTRIES = 0, 7, 8
PAGE_HEADER = 0x28
TRACK_STRINGS = 0x5E  # 21 u16 string offsets after the fixed part of a track row
TRACK_TITLE, TRACK_FILE_PATH = 17, 20


class PdbError(ValueError):
    """Not a readable export.pdb."""


def device_string(buf, pos):
    """A DeviceSQL string at buf[pos]: short ASCII (odd kind byte: length in its upper 7 bits, header included),
    long ASCII (0x40) or long UTF-16LE (0x90) with a u16 length (header of 4 bytes included)."""
    kind = buf[pos]
    if kind in (0x40, 0x90):
        (length,) = struct.unpack_from("<H", buf, pos + 1)
        raw = buf[pos + 4:pos + length]
        return raw.decode("utf-16-le" if kind == 0x90 else "ascii", errors="replace").rstrip("\x00")
    if kind & 1:
        return buf[pos + 1:pos + (kind >> 1)].decode("ascii", errors="replace")
    raise PdbError(f"unknown string kind {kind:#x} at {pos}")


def rows(buf, table, page_len, first, last):
    """(page offset, row offset) of every present row of a table, following its page chain."""
    seen, page = set(), first
    while page not in seen:
        seen.add(page)
        base = page * page_len
        if base + page_len > len(buf):
            raise PdbError(f"page {page} is past the end of the file")
        index, ptype, nxt = struct.unpack_from("<III", buf, base + 4)
        # 24 bits at 0x18: row offsets in use (13 bits, deleted rows included) + valid rows (11 bits); flags at 0x1B
        n, flags = int.from_bytes(buf[base + 24:base + 27], "little") & 0x1FFF, buf[base + 27]
        if ptype == table and not flags & 0x40:  # data page of this table
            for g in range((n + 15) // 16 if n else 0):
                end = base + page_len - g * 0x24
                (present,) = struct.unpack_from("<H", buf, end - 4)
                for r in range(min(16, n - 16 * g)):
                    if present >> r & 1:
                        (ofs,) = struct.unpack_from("<H", buf, end - 6 - 2 * r)
                        yield base, base + PAGE_HEADER + ofs
        if page == last:
            break
        page = nxt


def read_pdb(path):
    """{"tracks": {id: (title, path on the stick)}, "playlists": [(name, folder path list, [track ids])]}.
    Folders become path prefixes ("Sets/Friday"); playlists keep rekordbox's track order."""
    buf = Path(path).read_bytes()
    if len(buf) < 28 or struct.unpack_from("<I", buf, 0)[0] != 0:
        raise PdbError("not a DeviceSQL file")
    page_len, ntables = struct.unpack_from("<II", buf, 4)
    if page_len not in (512, 1024, 2048, 4096, 8192, 16384) or not 0 < ntables < 64:
        raise PdbError("bad header")
    tables = {}
    for i in range(ntables):
        ttype, _, first, last = struct.unpack_from("<IIII", buf, 28 + 16 * i)
        tables[ttype] = (first, last)

    def table(t):
        return rows(buf, t, page_len, *tables[t]) if t in tables else ()

    tracks = {}
    for _, at in table(TRACKS):
        (tid,) = struct.unpack_from("<I", buf, at + 72)
        offs = struct.unpack_from("<21H", buf, at + TRACK_STRINGS)
        tracks[tid] = (device_string(buf, at + offs[TRACK_TITLE]), device_string(buf, at + offs[TRACK_FILE_PATH]))
    nodes = {}  # id -> (parent, sort order, name, is folder)
    for _, at in table(PLAYLIST_TREE):
        parent, _, order, pid, folder = struct.unpack_from("<IIIII", buf, at)
        nodes[pid] = (parent, order, device_string(buf, at + 20), bool(folder))
    entries = {}
    for _, at in table(PLAYLIST_ENTRIES):
        index, tid, pid = struct.unpack_from("<III", buf, at)
        entries.setdefault(pid, []).append((index, tid))

    def where(pid):  # folder names from the root down
        out, seen = [], set()
        while pid in nodes and pid not in seen:
            seen.add(pid)
            out.append(nodes[pid][2])
            pid = nodes[pid][0]
        return out[::-1]

    playlists = [(nodes[pid][2], where(nodes[pid][0]), [tid for _, tid in sorted(entries.get(pid, []))])
                 for pid in sorted(nodes, key=lambda p: (where(nodes[p][0]), nodes[p][1])) if not nodes[pid][3]]
    return {"tracks": tracks, "playlists": playlists}


def pdb_playlists(root):
    """The rekordbox playlists of a stick as [(folder names, name, [song paths that exist])], or [] without one."""
    pdb = Path(root) / "PIONEER" / "rekordbox" / "export.pdb"
    if not pdb.is_file():
        return []
    data = read_pdb(pdb)
    out = []
    for name, folders, ids in data["playlists"]:
        songs = [Path(root) / data["tracks"][i][1].lstrip("/") for i in ids if i in data["tracks"]]
        out.append((folders, name, [s for s in songs if s.is_file()]))
    return out
