"""USB Manager: rekordbox export.pdb playlists, M3U append, copy to a stick. Run: uv run pytest

The PDB tests build a small export with the layout documented by crate-digger / rekordcrate. The reader was
also checked on real rekordbox exports (rekordcrate's data/pdb/num_rows: 3886 tracks, 104 playlist tree rows,
7440 entries, as its own tests expect); set DJACKED_PDB_FIXTURE to that export.pdb to re-run that check."""
import os
import struct
from pathlib import Path

import pytest

from djacked.rekordbox_pdb import read_pdb, rows

PAGE = 4096


def dstr(text):
    """DeviceSQL string: short ASCII when it fits, else long UTF-16LE."""
    if text.isascii() and len(text) < 126:
        return bytes([((len(text) + 1) << 1) | 1]) + text.encode()
    body = text.encode("utf-16-le")
    return bytes([0x90]) + struct.pack("<H", len(body) + 4) + b"\x00" + body


def track_row(tid, title, path):
    fixed = bytearray(0x5E)
    struct.pack_into("<HH", fixed, 0, 0x24, 0)
    struct.pack_into("<I", fixed, 72, tid)
    strings, offs = b"", []
    head = 0x5E + 21 * 2
    for i in range(21):
        offs.append(head + len(strings))
        strings += dstr({17: title, 20: path}.get(i, ""))
    return bytes(fixed) + struct.pack("<21H", *offs) + strings


def page(index, ptype, nxt, rows_, deleted=(), index_page=False):
    buf = bytearray(PAGE)
    heap = bytearray()
    offsets = []
    for r in rows_:
        offsets.append(len(heap))
        heap += r + b"\x00" * (-len(r) % 4)
    n = len(rows_)
    struct.pack_into("<IIIIII", buf, 0, 0, index, ptype, nxt, 1, 0)
    buf[24:27] = (n | (n << 13)).to_bytes(3, "little")
    buf[27] = 0x24 | (0x40 if index_page else 0)
    buf[0x28:0x28 + len(heap)] = heap
    for g in range((n + 15) // 16):
        end = PAGE - g * 0x24
        present = 0
        for r in range(min(16, n - 16 * g)):
            struct.pack_into("<H", buf, end - 6 - 2 * r, offsets[16 * g + r])
            present |= (16 * g + r not in deleted) << r
        struct.pack_into("<H", buf, end - 4, present)
    return bytes(buf)


def build_pdb(path):
    """Tracks over two chained pages (one deleted row, one index page skipped), a folder with two playlists."""
    tracks1 = [track_row(i, f"Track {i}", f"/Contents/A/{i}.mp3") for i in range(1, 21)]  # 2 row groups
    tracks2 = [track_row(21, "Ünïcødé ✓", "/Contents/B/ü.mp3")]
    tree_ = [struct.pack("<IIIII", 0, 0, 0, 100, 1) + dstr("Sets"),
             struct.pack("<IIIII", 100, 0, 2, 101, 0) + dstr("Friday"),
             struct.pack("<IIIII", 100, 0, 1, 102, 0) + dstr("Warm-up / early")]
    entries = [struct.pack("<III", 2, 21, 101), struct.pack("<III", 1, 3, 101), struct.pack("<III", 1, 5, 102)]
    pages = [b"", page(1, 0, 2, [], index_page=True), page(2, 0, 3, tracks1, deleted={4}), page(3, 0, 9, tracks2),
             page(4, 7, 9, tree_), page(5, 8, 9, entries)]
    head = bytearray(PAGE)
    struct.pack_into("<IIIIIII", head, 0, 0, PAGE, 3, 6, 5, 1, 0)
    for i, (t, first, last) in enumerate([(0, 1, 3), (7, 4, 4), (8, 5, 5)]):
        struct.pack_into("<IIII", head, 28 + 16 * i, t, 0, first, last)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(head) + b"".join(pages[1:]))


def test_read_pdb(tmp_path):
    pdb = tmp_path / "PIONEER" / "rekordbox" / "export.pdb"
    build_pdb(pdb)
    d = read_pdb(pdb)
    assert len(d["tracks"]) == 20 and 5 not in d["tracks"]  # 21 rows, #5 deleted; index page ignored
    assert d["tracks"][21] == ("Ünïcødé ✓", "/Contents/B/ü.mp3") and d["tracks"][3][1] == "/Contents/A/3.mp3"
    assert d["playlists"] == [("Warm-up / early", ["Sets"], [5]), ("Friday", ["Sets"], [3, 21])]  # sort order kept


def test_pdb_playlists_in_the_usb_tree(tmp_path):
    from djacked.usb import REKORDBOX_NODE, scan, tree
    build_pdb(tmp_path / "PIONEER" / "rekordbox" / "export.pdb")
    for rel in ("Contents/A/3.mp3", "Contents/B/ü.mp3"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"")
    lists, found = scan(tmp_path)
    assert found
    friday = next(entry for entry in lists if entry[0] == "◆ Friday")
    assert [p.name for p in friday[1]] == ["3.mp3", "ü.mp3"]  # rekordbox's order, only files on the stick
    top = tree(lists, tmp_path)
    sets = top["children"][REKORDBOX_NODE]["children"]["Sets"]
    assert set(sets["children"]) == {"Friday", "Warm-up - early"}  # a / in a name doesn't nest


def test_bad_pdb_is_ignored(tmp_path):
    from djacked.usb import scan
    (tmp_path / "PIONEER" / "rekordbox").mkdir(parents=True)
    (tmp_path / "PIONEER" / "rekordbox" / "export.pdb").write_bytes(b"\x00" * 10)
    (tmp_path / "x.mp3").write_bytes(b"")
    lists, found = scan(tmp_path)
    assert found and len(lists[0][1]) == 1


@pytest.mark.skipif(not os.environ.get("DJACKED_PDB_FIXTURE"), reason="real rekordbox export not available")
def test_real_rekordbox_export():
    path = Path(os.environ["DJACKED_PDB_FIXTURE"])
    buf = path.read_bytes()
    page_len, n = struct.unpack_from("<II", buf, 4)
    tables = {}
    for i in range(n):
        t, _, first, last = struct.unpack_from("<IIII", buf, 28 + 16 * i)
        tables[t] = (first, last)
    counts = {t: sum(1 for _ in rows(buf, t, page_len, *tables[t])) for t in (0, 7, 8, 2, 3)}
    assert counts == {0: 3886, 7: 104, 8: 7440, 2: 2216, 3: 2226}  # rekordcrate's tests/test_pdb_num_rows.rs


def test_append_m3u(tmp_path):
    from djacked.usb import append_m3u, read_m3u
    for n in "abc":
        (tmp_path / "Music" / f"{n}.mp3").parent.mkdir(exist_ok=True)
        (tmp_path / "Music" / f"{n}.mp3").write_bytes(b"")
    pl = tmp_path / "set.m3u"
    pl.write_text("#EXTM3U\n#EXTINF:1,keep me\nMusic/a.mp3", encoding="utf-8")  # no final newline
    t = {"duration": 61, "artists": ["X"], "name": "B"}
    assert append_m3u(pl, [(tmp_path / "Music" / "a.mp3", t), (tmp_path / "Music" / "b.mp3", t)]) == 1  # a is in
    assert pl.read_text() == "#EXTM3U\n#EXTINF:1,keep me\nMusic/a.mp3\n#EXTINF:61,X - B\nMusic/b.mp3\n"
    plain = tmp_path / "plain.m3u"
    plain.write_text("Music/a.mp3\n")
    assert append_m3u(plain, [(tmp_path / "Music" / "c.mp3", t)]) == 1
    assert plain.read_text() == "Music/a.mp3\nMusic/c.mp3\n" and len(read_m3u(plain)) == 2


def test_copy_songs(tmp_path):
    import json
    from djacked.usb import copy_songs
    src, stick = tmp_path / "downloads", tmp_path / "stick"
    (src / "House").mkdir(parents=True)
    stick.mkdir()
    for n in ("A - x.mp3", "B - y.mp3"):
        (src / "House" / n).write_bytes(b"audio" * 10)
    (src / "djacked-library.json").write_text(json.dumps(
        {"House/A - x.mp3": {"track": {"name": "x"}, "analysis": {"bpm": 124, "cues": []}}}))
    outside = tmp_path / "elsewhere.mp3"
    outside.write_bytes(b"zz")
    (stick / "House").mkdir()
    (stick / "House" / "B - y.mp3").write_bytes(b"audio" * 10)  # already on the stick
    songs = [src / "House" / "A - x.mp3", src / "House" / "B - y.mp3", outside]
    events = list(copy_songs(songs, src, stick, playlist="Friday"))
    assert [e[3] for e in events] == ["copied", "same", "copied"] and events[-1][:2] == (3, 3)
    assert (stick / "House" / "A - x.mp3").read_bytes() == b"audio" * 10 and (stick / "Friday" / "elsewhere.mp3").exists()
    assert not list(stick.rglob("*.part"))
    lib = json.loads((stick / "djacked-library.json").read_text())
    assert lib["House/A - x.mp3"]["analysis"]["bpm"] == 124  # the analysis came along
    m3u = (stick / "Friday.m3u8").read_text().splitlines()
    assert [ln for ln in m3u if not ln.startswith("#")] == ["House/A - x.mp3", "House/B - y.mp3", "Friday/elsewhere.mp3"]
    list(copy_songs(songs, src, stick, playlist="Friday"))  # again: nothing doubles
    assert len([ln for ln in (stick / "Friday.m3u8").read_text().splitlines() if not ln.startswith("#")]) == 3


def test_copy_refuses_without_space(tmp_path):
    from unittest import mock
    from djacked.usb import copy_songs
    (tmp_path / "a.mp3").write_bytes(b"x" * 100)
    (tmp_path / "stick").mkdir()
    with mock.patch("djacked.usb.shutil.disk_usage", return_value=mock.Mock(free=10)):
        with pytest.raises(OSError, match="not enough space"):
            list(copy_songs([tmp_path / "a.mp3"], tmp_path, tmp_path / "stick"))


def test_append_m3u_keeps_a_legacy_file_byte_for_byte(tmp_path):
    from djacked.usb import append_m3u
    (tmp_path / "Café.mp3").write_bytes(b"")
    (tmp_path / "new.mp3").write_bytes(b"")
    (tmp_path / "日本.mp3").write_bytes(b"")
    pl = tmp_path / "old.m3u"
    old = "#EXTM3U\r\n#EXTINF:1,Café\r\nCafé.mp3\r\n".encode("cp1252")  # Windows code page, CRLF
    pl.write_bytes(old)
    t = {"duration": 2, "artists": ["X"], "name": "N"}
    assert append_m3u(pl, [(tmp_path / "Café.mp3", t), (tmp_path / "new.mp3", t), (tmp_path / "日本.mp3", t)]) == 1
    data = pl.read_bytes()
    assert data.startswith(old) and data[len(old):] == b"#EXTINF:2,X - N\r\nnew.mp3\r\n"  # 日本 can't be cp1252


def test_read_legacy_m3u(tmp_path):
    from djacked.usb import read_m3u
    (tmp_path / "Café.mp3").write_bytes(b"")
    (tmp_path / "pl.m3u").write_bytes("Café.mp3\r\n".encode("cp1252"))
    (tmp_path / "bom.m3u8").write_bytes("﻿Café.mp3\n".encode("utf-8"))
    assert [p.name for p in read_m3u(tmp_path / "pl.m3u")] == ["Café.mp3"]
    assert [p.name for p in read_m3u(tmp_path / "bom.m3u8")] == ["Café.mp3"]


def test_copy_plan_names_fit_fat32(tmp_path):
    from djacked.usb import copy_plan
    src = tmp_path / "Music"
    plan = copy_plan([src / "Mixes: 2024" / 'Artist - Remix? "Live".mp3', src / "House" / "A - x.mp3"], src, tmp_path / "S")
    assert [d.relative_to(tmp_path / "S").as_posix() for _, d in plan] == ["Mixes_ 2024/Artist - Remix_ _Live_.mp3",
                                                                            "House/A - x.mp3"]


def test_copy_goes_on_when_a_source_is_gone(tmp_path):
    from djacked.usb import copy_songs
    (tmp_path / "a.mp3").write_bytes(b"a")
    (tmp_path / "stick").mkdir()
    events = list(copy_songs([tmp_path / "gone.mp3", tmp_path / "a.mp3"], tmp_path, tmp_path / "stick"))
    assert events[0][3].startswith("FAILED: not found") and events[1][3] == "copied"
    assert (tmp_path / "stick" / "a.mp3").exists()
