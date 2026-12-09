"""Serato crates: bytes read back by serato-tools (optional), library choice, drive-relative paths."""
import os
from pathlib import Path

import pytest

from djacked import serato


def test_crate_read_by_serato_tools(tmp_path):
    Crate = pytest.importorskip("serato_tools.crate").Crate
    lib = tmp_path / "Music" / "_Serato_"
    songs = [tmp_path / "dl" / "House" / "A - x.mp3", tmp_path / "dl" / "House" / "Ünï - ✓.flac"]
    [crate] = serato.write_crates({"House": songs}, (lib, tmp_path))
    assert crate == lib / "Subcrates" / "djacked%%House.crate" and not list(lib.rglob("*.part"))
    c = Crate(crate)
    assert [str(p) for p in c.get_track_relpaths()] == ["dl/House/A - x.mp3", "dl/House/Ünï - ✓.flac"]


def test_crate_bytes_layout():
    data = serato.crate_bytes(["a/b.mp3"])
    assert data.startswith(b"vrsn" + len(serato.text(serato.CRATE_VERSION)).to_bytes(4, "big"))
    assert data.endswith(b"otrk\x00\x00\x00\x16ptrk\x00\x00\x00\x0e" + "a/b.mp3".encode("utf-16-be"))


def test_which_library(tmp_path, monkeypatch):
    stick, home = tmp_path / "STICK", tmp_path / "home"
    (stick / "_Serato_").mkdir(parents=True)
    (home / "Music").mkdir(parents=True)
    monkeypatch.setattr(serato.Path, "home", lambda: home)
    monkeypatch.setattr(serato, "mount_root", lambda p: stick if str(p).startswith(str(stick)) else Path("/"))
    assert serato.serato_library(stick / "House" / "x.mp3") == (stick / "_Serato_", stick)  # the stick's own
    assert serato.serato_library(home / "dl" / "x.mp3") is None  # no home library yet: nothing written
    (home / "Music" / "_Serato_").mkdir()
    system = Path(home.resolve().anchor)  # / or C:\
    assert serato.serato_library(home / "dl" / "x.mp3") == (home / "Music" / "_Serato_", system)
    expect = os.path.splitdrive(str((home / "dl" / "x.mp3").resolve()))[1].replace(os.sep, "/").lstrip("/")
    assert serato.relpath(home / "dl" / "x.mp3", system) == expect
    assert serato.write_crates({"Empty": []}) == []


def test_export_writes_crates_only_when_asked(tmp_path, monkeypatch):
    from test_export import lib_on_disk
    from djacked.export import export_all
    lib = lib_on_disk(tmp_path)
    monkeypatch.setattr(serato, "serato_library", lambda p: (tmp_path / "_Serato_", tmp_path))
    assert not [w for w in export_all(lib, tmp_path, tmp_path / "rekordbox.xml") if w.suffix == ".crate"]
    crates = [w.name for w in export_all(lib, tmp_path, tmp_path / "rekordbox.xml", what=["serato"]) if w.suffix == ".crate"]
    assert crates == ["djacked%%House.crate", "djacked%%Techno.crate"]


def test_paths_like_serato_on_windows_and_macos():
    import ntpath
    import posixpath
    assert serato.relpath(r"E:\House\A - x.mp3", "E:\\", ntpath) == "House/A - x.mp3"  # a stick's own library
    assert serato.relpath(r"C:\Users\me\Music\dl\x.mp3", "C:\\", ntpath) == "Users/me/Music/dl/x.mp3"  # home library
    assert serato.relpath(r"D:\Music\x.mp3", "C:\\", ntpath) == "Music/x.mp3"  # another drive: the drive is dropped
    assert serato.relpath("/Volumes/STICK/House/x.mp3", "/Volumes/STICK", posixpath) == "House/x.mp3"
    assert serato.relpath("/Volumes/STICK/House/x.mp3", "/", posixpath) == "Volumes/STICK/House/x.mp3"
