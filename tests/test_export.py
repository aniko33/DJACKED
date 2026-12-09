"""Exports: Traktor NML, M3U8 per playlist folder, ReplayGain tags. Run: uv run pytest"""
import subprocess
import xml.etree.ElementTree as ET

import mutagen
import pytest

from djacked.export import export_all, nml_key, nml_location
from djacked.tags import write_replaygain
from djacked.util import windows_root

T = {"id": "x", "name": "Song", "artists": ["A"], "album": "LP", "album_artist": "A", "track_number": 1, "disc": 1,
     "cover": None, "date": "2024-05-01", "duration": 1.0, "bpm": 124.0,
     "key": "Am", "camelot": "8A", "features": {}, "playlist": "House"}
A = {"bpm": 124.0, "tempo": [[0.25, 124.0]], "cues": [[0.25, "Intro"], [16.0, "Chorus"]], "duration": 1.0,
     "loops": [[0.25, 8.0, "Intro loop"]], "key": [9, 0], "version": 5}


def lib_on_disk(tmp_path):
    for k in ("House/A - Song.mp3", "Techno/B - Other.flac"):
        (tmp_path / k).parent.mkdir(exist_ok=True)
        (tmp_path / k).write_bytes(b"x" * 2048)
    return {"House/A - Song.mp3": {"track": T, "analysis": A},
            "Techno/B - Other.flac": {"track": {**T, "name": "Other", "artists": ["B"], "key": "F#", "playlist": "Techno"},
                                      "analysis": None}}


def test_export_all(tmp_path):
    written = export_all(lib_on_disk(tmp_path), tmp_path, tmp_path / "out" / "rekordbox.xml")
    assert [p.name for p in written] == ["rekordbox.xml", "collection.nml", "House.m3u8", "Techno.m3u8"]
    assert 'Metro="4/4"' in (tmp_path / "out" / "rekordbox.xml").read_text()
    assert (tmp_path / "House" / "House.m3u8").read_text() == "#EXTM3U\n#EXTINF:1,A - Song\nA - Song.mp3\n"
    nml = ET.parse(tmp_path / "out" / "collection.nml").getroot()
    entries = nml.findall("COLLECTION/ENTRY")
    assert len(entries) == 2 and entries[0].get("TITLE") == "Song"
    cues = entries[0].findall("CUE_V2")
    assert [(c.get("TYPE"), c.get("HOTCUE"), c.get("START")) for c in cues] == [
        ("4", "-1", "250.000000"), ("0", "0", "250.000000"), ("0", "1", "16000.000000"), ("5", "-1", "250.000000")]
    assert cues[0].find("GRID").get("BPM") == "124.000000" and cues[3].get("LEN") == "7750.000000"
    assert entries[0].find("MUSICAL_KEY").get("VALUE") == "21" and entries[1].find("MUSICAL_KEY").get("VALUE") == "6"
    loc = entries[0].find("LOCATION")
    keys = [e.get("KEY") for e in nml.iter("PRIMARYKEY")]
    assert keys[0] == loc.get("VOLUME") + loc.get("DIR") + loc.get("FILE")  # playlists point at collection entries
    assert [n.get("NAME") for n in nml.iter("NODE") if n.get("TYPE") == "PLAYLIST"] == ["House", "Techno"]


def test_export_for_windows(tmp_path, monkeypatch):
    """Paths for a Windows PC: an explicit folder, or a bare drive letter = the folder's place on its mount."""
    win = windows_root(tmp_path, r"E:\DJ Music")
    export_all(lib_on_disk(tmp_path), tmp_path, tmp_path / "rekordbox.xml", win=win)
    locs = [t.get("Location") for t in ET.parse(tmp_path / "rekordbox.xml").getroot().iter("TRACK") if t.get("Location")]
    assert locs == ["file://localhost/E:/DJ%20Music/House/A%20-%20Song.mp3", "file://localhost/E:/DJ%20Music/Techno/B%20-%20Other.flac"]
    loc = ET.parse(tmp_path / "collection.nml").getroot().find("COLLECTION/ENTRY/LOCATION")
    assert (loc.get("VOLUME"), loc.get("DIR"), loc.get("FILE")) == ("E:", "/:DJ Music/:House/:", "A - Song.mp3")
    monkeypatch.setattr("os.path.ismount", lambda p: str(p) == str(tmp_path.parent))  # tmp_path's parent = the stick
    assert str(windows_root(tmp_path / "Music", "e:")) == rf"e:\{tmp_path.name}\Music"
    assert windows_root(tmp_path, "") is None
    with pytest.raises(ValueError):
        windows_root(tmp_path, "Music")


def test_nml_locations_on_windows_and_macos():
    from pathlib import PurePosixPath, PureWindowsPath
    assert nml_location(PureWindowsPath(r"C:\Users\me\Music\a b\x.mp3"), "win32") == ("C:", "/:Users/:me/:Music/:a b/:", "x.mp3")
    assert nml_location(PureWindowsPath(r"E:\House\x.mp3"), "win32") == ("E:", "/:House/:", "x.mp3")
    assert nml_location(PurePosixPath("/Volumes/STICK/House/x.mp3"), "darwin") == ("STICK", "/:House/:", "x.mp3")
    assert nml_location(PurePosixPath("/Users/me/Music/x.mp3"), "darwin") == ("Macintosh HD", "/:Users/:me/:Music/:", "x.mp3")


def test_nml_helpers(tmp_path):
    vol, dir_, file = nml_location(tmp_path / "a b" / "x.mp3")
    assert file == "x.mp3" and dir_.startswith("/:") and dir_.endswith("a b/:")
    assert nml_key({"key": "C", "key_estimated": False}, None) == 0 and nml_key({"key": "Bm"}, None) == 23
    assert nml_key({"key": ""}, None) is None


@pytest.mark.parametrize("fmt,codec", [("mp3", ["-c:a", "libmp3lame"]), ("flac", []), ("m4a", ["-c:a", "aac"]),
                                       ("opus", ["-c:a", "libopus"]), ("aiff", [])])
def test_replaygain(tmp_path, fmt, codec):
    f = tmp_path / f"t.{fmt}"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", *codec, str(f)], check=True)
    assert write_replaygain(f, {"lufs": -9.5, "peak": 0.98})
    assert write_replaygain(f, {"lufs": -9.5, "peak": 0.98})  # rewriting replaces
    tags = mutagen.File(f).tags
    def first(v):
        v = v.text[0] if hasattr(v, "text") else v[0]
        return bytes(v).decode() if isinstance(v, (bytes, bytearray)) or type(v).__name__ == "MP4FreeForm" else str(v)
    vals = {str(k).upper(): first(v) for k, v in (tags.items() if hasattr(tags, "items") else tags)}
    gain = next(v for k, v in vals.items() if k.endswith("REPLAYGAIN_TRACK_GAIN"))
    assert gain == "-8.50 dB" and sum(k.endswith("REPLAYGAIN_TRACK_GAIN") for k in vals) == 1
    if fmt == "opus":
        assert vals["R128_TRACK_GAIN"] == str(round(-13.5 * 256))
    assert not write_replaygain(f, None)


def test_estimated_features_are_marked(tmp_path):
    from djacked.tags import write_estimated_features
    f = tmp_path / "t.flac"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", str(f)], check=True)
    assert write_estimated_features(f, {"energy": 0.734, "valence": None})
    m = mutagen.File(f)
    assert m["ENERGY"] == ["73"] and m["DJACKED_FEATURES"] == ["estimated"] and "VALENCE" not in m
    assert not write_estimated_features(f, {})


def test_m3u_only_for_djacked_folders(tmp_path):
    from djacked.export import write_m3us
    lib = lib_on_disk(tmp_path)
    (tmp_path / "Artist" / "Album").mkdir(parents=True)
    (tmp_path / "Artist" / "Album" / "01.mp3").write_bytes(b"")
    lib["Artist/Album/01.mp3"] = {"track": {**T, "id": "", "playlist": "Album"}, "analysis": None}  # found on disk
    assert sorted(p.name for p in write_m3us(lib, tmp_path)) == ["House.m3u8", "Techno.m3u8"]


def test_independent_readers(tmp_path):
    """pyrekordbox and traktor-nml-utils (pip install them; not djacked dependencies) read our exports back."""
    rbxml = pytest.importorskip("pyrekordbox.rbxml")
    nml_utils = pytest.importorskip("traktor_nml_utils")
    export_all(lib_on_disk(tmp_path), tmp_path, tmp_path / "out" / "rekordbox.xml")
    x = rbxml.RekordboxXml(tmp_path / "out" / "rekordbox.xml")
    song = next(t for t in x.get_tracks() if t.Name == "Song")
    assert [(te.Bpm, te.Metro) for te in song.tempos] == [(124.0, "4/4")]
    marks = [(m.Name, m.Type, float(m.Start), m.Num) for m in song.marks]
    assert ("Intro", "cue", 0.25, 0) in marks and ("Intro", "cue", 0.25, -1) in marks and ("Chorus", "cue", 16.0, 1) in marks
    assert ("Intro loop", "loop", 0.25, -1) in marks
    c = nml_utils.TraktorCollection(path=tmp_path / "out" / "collection.nml")
    entry = next(e for e in c.nml.collection.entry if e.title == "Song")
    assert entry.musical_key.value_attribute == 21 and round(entry.tempo.bpm) == 124
    assert [(q.name, q.type, q.hotcue) for q in entry.cue_v2] == [
        ("AutoGrid", 4, -1), ("Intro", 0, 0), ("Chorus", 0, 1), ("Intro loop", 5, -1)]


def test_replaygain_later_measures_without_reanalysing(tmp_path):
    """Analysed with ReplayGain off (no loudness measured, faster), then on: the tags come without a new analysis."""
    import json
    from unittest import mock
    from djacked import library as L
    f = tmp_path / "PL" / "A - x.flac"
    f.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=2", str(f)], check=True)
    a = {**A, "version": L.VERSION, "loudness": None}
    (tmp_path / "djacked-library.json").write_text(json.dumps({"PL/A - x.flac": {"track": T, "analysis": a}}))
    with mock.patch.object(L, "analyse", side_effect=AssertionError("must not re-analyse")):
        lib, failed = L.analyse_files([("PL/A - x.flac", T)], tmp_path, replaygain=True)
    assert not failed and lib["PL/A - x.flac"]["analysis"]["loudness"]["lufs"] < 0
    assert mutagen.File(f)["REPLAYGAIN_TRACK_GAIN"][0].endswith(" dB")
    saved = json.loads((tmp_path / "djacked-library.json").read_text())
    assert saved["PL/A - x.flac"]["analysis"]["loudness"]  # kept for the Analyzer and the next run


def test_same_folder_name_twice_keeps_both_crates(tmp_path):
    from djacked.export import playlist_groups
    lib = {"2024/Set/a.mp3": {"track": T}, "2025/Set/b.mp3": {"track": T}}
    assert sorted(playlist_groups(lib, tmp_path)) == ["2024-Set", "2025-Set"]


def test_traktor_grid_uses_the_first_tempo_piece(tmp_path):
    lib = lib_on_disk(tmp_path)
    lib["House/A - Song.mp3"]["analysis"] = {**A, "bpm": 121.0, "tempo": [[0.25, 118.0], [60.0, 124.0]]}
    export_all(lib, tmp_path, tmp_path / "rekordbox.xml")
    grid = ET.parse(tmp_path / "collection.nml").getroot().find("COLLECTION/ENTRY/CUE_V2/GRID")
    assert grid.get("BPM") == "118.000000"  # was the median 121: drifts off the 118 BPM piece


def test_profile_round_trip(tmp_path, monkeypatch):
    """Export a DJACKED profile on 'computer A', import it on 'B': analyses for songs B has, settings minus folders."""
    import json
    from types import SimpleNamespace
    import djacked.profile as profile
    from djacked.util import save_settings, settings
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir()
    save_settings({"theme": "amber", "out": str(a), "export": str(a)})
    written = export_all(lib_on_disk(a), a, a / "rekordbox.xml", what=["profile"])
    assert [w.name for w in written] == ["djacked-profile.json"]
    assert "out" not in json.loads(written[0].read_text())["settings"]

    (b / "House").mkdir(parents=True)
    (b / "House" / "A - Song.mp3").write_bytes(b"x")  # B has one of the two songs (Techno not copied yet)
    (b / "djacked-library.json").write_text(json.dumps({"House/A - Song.mp3": {"track": T, "analysis": None}}))
    save_settings({"theme": "djacked", "out": str(b)})
    assert profile.import_profile(written[0], b) == {"taken": 1, "kept": 0, "missing": 1, "different": 0}
    assert json.loads((b / "djacked-library.json").read_text())["House/A - Song.mp3"]["analysis"] == A
    assert settings() == {"theme": "amber", "out": str(b)}
    assert profile.import_profile(written[0], b, with_settings=False)["kept"] == 1  # same version: B's stays

    monkeypatch.setattr(profile.mutagen, "File", lambda f: SimpleNamespace(info=SimpleNamespace(length=200.0)))
    assert not profile.same_file(b / "House" / "A - Song.mp3", {"duration": 180.0})  # same name, other download
    (a / "other.json").write_text('{"x": 1}')
    with pytest.raises(ValueError):
        profile.read_profile(a / "other.json")
