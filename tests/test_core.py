"""Fast checks of the pure logic (no network, no real downloads). Run: uv run pytest"""
from unittest import mock

import numpy as np

from djacked import features
from djacked.analysis import best_tempo, detect_key, snap_phase
from djacked.download import other_version
from djacked.rekordbox import _x
from djacked.spotify import _track
from djacked.tracks import best_key
from djacked.util import safe

SR, FPS = 22050, 22050 / 512


def kicks(bpm, first, seconds=60):
    """Synthetic four-on-the-floor kick: 60 Hz bursts with a sharp attack, as audio and as an onset envelope."""
    y = np.zeros(SR * seconds, np.float32)
    burst = np.sin(2 * np.pi * 60 * np.arange(2000) / SR) * np.exp(-np.arange(2000) / 600)
    times = np.arange(first, seconds - 0.2, 60 / bpm)
    for t in times:
        i = int(t * SR)
        y[i:i + 2000] += burst[:len(y) - i]
    env = np.zeros(int(seconds * FPS))
    env[(times * FPS).astype(int)] = 1.0
    return y, env


def test_tempo_beats_a_wrong_tracker_guess():
    _, env = kicks(124.7, 0.3)
    assert abs(best_tempo(env, FPS, [123.0, None])[0] - 124.7) < 0.05  # tracker 1.3 % off (was kept before)
    assert abs(best_tempo(env, FPS, [83.1, None])[0] - 124.7) < 0.05  # tracker at 2/3 of the tempo


def test_phase_snaps_to_the_kick_attack():
    y, _ = kicks(125, 0.2)
    first = snap_phase(y, SR, 0.2 - 0.04, 60 / 125)  # coarse phase 40 ms early, like the STFT gives
    assert abs(first - 0.2) < 0.01


def test_key_profile():
    chroma = np.zeros((12, 10))
    chroma[[9, 0, 4]] = 1  # A minor triad: A C E
    assert detect_key(chroma) == (9, 0)


def test_best_key_priority():
    t = {"key": "C", "key_estimated": False}
    assert best_key(t, {"key": [9, 0]}) == "C"  # Spotify's key wins
    assert best_key({**t, "key_estimated": True}, {"key": [9, 0]}) == "Am"  # audio beats ReccoBeats
    assert best_key({"key": ""}, None) == ""


def test_safe_names():
    assert safe("..") == "_" and safe("") == "_" and safe("a/b") == "a_b" and safe("Mr.") == "Mr"
    assert safe("con") == "_con" and safe("Nul.mp3") == "_Nul.mp3" and safe("a\x01b ") == "a_b" and safe("Console") == "Console"


def test_other_versions():
    t = {"name": "Push The Feeling On - Mk Dub Revisited Edit"}
    assert other_version({"title": "Push The Feeling On (Karaoke Version)"}, t)
    assert other_version({"title": "Push The Feeling On (Sped Up)"}, t)
    assert not other_version({"title": "Push The Feeling On (MK Dub Remix)"}, t)  # dub/edit/mix: remix is fine
    assert not other_version({"title": "Special Delivery"}, {"name": "Special Delivery"})  # whole words only
    assert other_version({"title": "Song (Live)"}, {"name": "Song"})


def test_odd_playlist_items_are_skipped():
    assert _track({"itemV2": {"data": {"__typename": "Track", "uri": "spotify:track:x"}}}) is None  # no name etc.
    assert _track({}) is None


def test_null_key_from_reccobeats():
    t = {"id": "a", "bpm": None, "key": "", "camelot": "", "features": {}}
    with mock.patch.object(features, "cache_get", return_value={"a": {"key": None, "mode": 1, "tempo": 120}}):
        features.add_features([t])
    assert t["bpm"] == 120 and t["key"] == ""


def test_xml_text_drops_control_chars():
    assert _x("a\x01b\x0bc\td") == "abc\td" and _x(None) == ""


def test_remove_duplicates(tmp_path):
    from djacked.library import duplicates, remove_duplicates
    keys = ["PL/A - x.mp3", "PL/A - x.flac", "PL/B - y.mp3", "PL/C - z.opus", "PL/C - z.wav", "Other/A - x.flac"]
    for k in keys:
        (tmp_path / k).parent.mkdir(exist_ok=True)
        (tmp_path / k).write_bytes(b"")
    assert duplicates(keys) == {"PL/A - x": ["PL/A - x.mp3", "PL/A - x.flac"], "PL/C - z": ["PL/C - z.opus", "PL/C - z.wav"]}
    assert remove_duplicates(tmp_path, keys, "flac") == ["PL/A - x.mp3"]  # C - z has no flac: left alone
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.glob("*/*")) == sorted(set(keys) - {"PL/A - x.mp3"})


def test_sort_rows_table_columns():
    from djacked.tui.sorting import sort_rows
    rows = [("b.mp3", {"name": "B", "artists": ["x"], "playlist": "Z"}, None),
            ("a.flac", {"name": "A", "artists": ["y"], "playlist": "Y"}, {"cues": [(0, "Intro")]})]
    ext = lambda r: (*r[1:], {"fmt": r[0].rsplit(".")[1]})
    assert [r[0] for r in sort_rows(rows, "fmt", False, ext)] == ["a.flac", "b.mp3"]
    assert [r[0] for r in sort_rows(rows, "playlist", True, ext)] == ["b.mp3", "a.flac"]
    assert [r[0] for r in sort_rows(rows, "cues", False, ext)] == ["a.flac", "b.mp3"]  # no cues = last


def test_camelot_match():
    from djacked.tui.sorting import camelot_match
    assert camelot_match((8, "A"), (8, "A")) and camelot_match((8, "A"), (8, "B"))  # same / relative major
    assert camelot_match((8, "A"), (9, "A")) and camelot_match((12, "B"), (1, "B"))  # ±1, wraps around the wheel
    assert not camelot_match((8, "A"), (9, "B")) and not camelot_match((8, "A"), (10, "A"))


def test_seltable_ranges():
    import asyncio
    from textual.app import App
    from djacked.tui.widgets import SelTable

    class Demo(App):
        def compose(self):
            yield SelTable()

    async def run():
        app = Demo()
        async with app.run_test() as pilot:
            t = app.query_one(SelTable)
            t.add_column("#")
            for i in range(10):
                t.add_row(str(i + 1))
            t.focus()
            await pilot.press("shift+down", "shift+down")
            assert t.selected == {0, 1, 2} and t.selection_info() == "3 selected · range from #1"
            await pilot.press("up", "shift+down")  # starts on a selected row: deselects
            assert t.selected == {0} and "deselecting from #2" in t.selection_info()
            await pilot.press("end")
            assert t.cursor_row == 9
            await pilot.press("escape")
            assert not t.selected and t.border_subtitle == ""
    asyncio.run(run())


def _parse_serato_markers2(data):
    """Independent decoder (serato-tags' parse logic): [(index, ms, (r, g, b), name)]."""
    import base64, struct
    assert data[:2] == b"\x01\x01"
    b64 = data[2:data.index(b"\x00", 2)].replace(b"\n", b"")
    body = base64.b64decode(b64 + (b"A==" if len(b64) % 4 == 1 else b"=" * (-len(b64) % 4)))
    assert body[:2] == b"\x01\x01"
    pos, cues = 2, []
    while body[pos:pos + 1] != b"\x00":
        end = body.index(b"\x00", pos)
        name = body[pos:end].decode()
        (size,) = struct.unpack(">I", body[end + 1:end + 5])
        d = body[end + 5:end + 5 + size]
        pos = end + 5 + size
        if name == "CUE":
            cues.append((d[1], struct.unpack(">I", d[2:6])[0], tuple(d[7:10]), d[12:d.index(b"\x00", 12)].decode()))
    return cues


def test_serato_cues(tmp_path):
    import base64, shutil, subprocess
    import pytest
    from mutagen import File
    from djacked.tags import SERATO_ENVELOPE, serato_markers2, write_cues
    cues = [[0.0, "Intro"], [31.25, "Vocal"], [62.5, "Chorus"], [200.123, "Outro"]]
    want = [(0, 0, (0x5f, 0x87, 0xaf), "Intro"), (1, 31250, (0x5f, 0xd7, 0xaf), "Vocal"),
            (2, 62500, (0xff, 0x9f, 0x43), "Chorus"), (3, 200123, (0x5f, 0x87, 0xaf), "Outro")]
    data = serato_markers2(cues)
    assert len(data) >= 470 and _parse_serato_markers2(data) == want
    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    for fmt in ("mp3", "aiff", "wav", "flac", "m4a"):
        f = tmp_path / f"x.{fmt}"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", str(f)], check=True)
        assert write_cues(f, cues) and write_cues(f, cues)  # twice: replaced, not duplicated
        tags = File(f).tags
        if fmt in ("mp3", "aiff", "wav"):
            frames = tags.getall("GEOB:Serato Markers2")
            assert len(frames) == 1
            raw = frames[0].data
        else:
            v = tags["SERATO_MARKERS_V2"][0] if fmt == "flac" else bytes(tags["----:com.serato.dj:markersv2"][0])
            raw = base64.b64decode(v)
            assert raw.startswith(SERATO_ENVELOPE)
            raw = raw[len(SERATO_ENVELOPE):]
        assert _parse_serato_markers2(raw) == want, fmt
    assert not write_cues(tmp_path / "x.opus", cues)


def test_usb_scan(tmp_path):
    from djacked.usb import camelot, read_m3u, scan, tree, write_m3u
    assert [camelot(k) for k in ("Am", "C", "Ebm", "F# minor", "8a", "nope")] == ["8A", "8B", "2A", "11A", "8A", ""]
    (tmp_path / "House").mkdir()
    (tmp_path / "PIONEER").mkdir()
    (tmp_path / "Genres" / "Techno").mkdir(parents=True)
    for f in ("House/A - x.mp3", "House/B - y.flac", "top.wav", "PIONEER/skip.mp3", "House/._A - x.mp3",
              "Genres/Techno/C - z.mp3"):
        (tmp_path / f).write_bytes(b"")
    (tmp_path / "set.m3u8").write_text("#EXTM3U\nHouse/B - y.flac\nmissing.mp3\n")
    lists, rekordbox = scan(tmp_path)
    got = {name: [p.relative_to(tmp_path).as_posix() for p in songs] for name, songs, _ in lists}
    assert got == {"★ all songs": ["Genres/Techno/C - z.mp3", "House/A - x.mp3", "House/B - y.flac", "top.wav"],
                   "▤ set": ["House/B - y.flac"], "(top folder)": ["top.wav"],
                   "House": ["House/A - x.mp3", "House/B - y.flac"], "Genres/Techno": ["Genres/Techno/C - z.mp3"]}
    assert not rekordbox
    top = tree(lists, tmp_path)
    assert lists[top["index"]][0] == "(top folder)" and set(top["children"]) == {"House", "Genres", "▤ set"}
    genres = top["children"]["Genres"]  # no music of its own: gets every song below it
    assert lists[genres["index"]][0] == "Genres" and [p.name for p in lists[genres["index"]][1]] == ["C - z.mp3"]
    assert set(genres["children"]) == {"Techno"}
    songs = lists[top["children"]["House"]["index"]][1]
    write_m3u(tmp_path / "new.m3u8", [(s, {"name": s.stem, "artists": ["a"], "duration": 61.4}) for s in songs])
    assert read_m3u(tmp_path / "new.m3u8") == songs
    assert "#EXTINF:61,a - A - x\nHouse/A - x.mp3" in (tmp_path / "new.m3u8").read_text()


def test_analyse_rejects_silent_file(tmp_path):
    import subprocess
    import pytest
    from djacked.analysis import analyse
    f = tmp_path / "silent.flac"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=d=5", str(f)], check=True)
    with pytest.raises(ValueError, match="silent"):
        analyse(f)


def test_tempo_scan_needs_no_guess():
    from djacked.analysis import scan_tempo
    _, env = kicks(126.0, 0.25, 90)
    assert any(abs(b - 126) <= 0.5 for b in scan_tempo(env - env.mean(), FPS)[:1])  # strongest pulse rate
    assert abs(best_tempo(env, FPS, scan_tempo(env - env.mean(), FPS), multiples=(1,))[0] - 126) < 0.05


def test_tempo_refines_past_the_2_percent_window():
    _, env = kicks(132.0, 0.1, 90)
    assert abs(best_tempo(env, FPS, [129.2, None])[0] - 132.0) < 0.02  # 129.2 * 1.02 = 131.78 stopped short


def test_beat_phase_ignores_off_beat_kicks():
    from djacked.analysis import beat_phase
    period, n = 60 / 92, int(60 * FPS)
    env = np.zeros(n)
    for b in range(80):  # kick on beat 1 and on the and-of-3, snares on 2 and 4: the beats are 0, 1, 2, 3
        t0 = 0.3 + b * 4 * period
        for at, amp in ((0, 1.0), (2.5, 1.0), (1, 0.8), (3, 0.8)):
            i = int((t0 + at * period) * FPS)
            if i < n:
                env[i] += amp
    first = beat_phase(env, FPS, period)
    assert min(abs(first - 0.3), period - abs(first - 0.3)) < 0.03


def _structure(bpm, pattern, hint, swing=0.0):
    import sys
    sys.path.insert(0, "tests")
    from bench_genres import track
    from djacked.analysis import structure
    return structure(track(bpm, pattern, bars=48, swing=swing), hint)


def test_grid_without_spotify_bpm():
    """Local files have no Spotify BPM: a steady track must still get one constant grid at the right tempo."""
    for hint in (None, 120.0):  # missing / 4 % off (was 123 BPM in 3 pieces for a 126 BPM track)
        s = _structure(126.0, "four", hint)
        assert not s["dynamic"] and abs(s["bpm"] - 126) < 0.05


def test_grid_for_hip_hop_and_dnb():
    s = _structure(92.0, "hiphop", None, swing=0.33)  # kicks on 1 and the and-of-3: was a tracked, wobbly grid
    assert not s["dynamic"] and abs(s["bpm"] - 92) < 0.05
    s = _structure(174.0, "dnb", 174.0)  # was 172.27 BPM, dynamic
    assert not s["dynamic"] and abs(s["bpm"] - 174) < 0.05


def test_downbeat_from_harmony_when_the_kick_is_flat():
    from djacked.analysis import downbeat_phase
    beats, frames = 64, np.arange(64) * 20
    chroma = np.zeros((12, beats * 20))
    for b in range(beats):  # a new chord every 4 beats, starting on beat 2 of the grid
        bar = (b - 2) // 4
        chroma[[(bar * 5) % 12, (bar * 5 + 4) % 12], b * 20:(b + 1) * 20] = 1
    assert downbeat_phase(np.ones(beats), chroma, frames) == 2  # four-on-the-floor: harmony decides
    kick = np.ones(beats)
    kick[1::4] = 3  # a strong bass hit on beat 1 of the grid, flat chords: the kick decides
    assert downbeat_phase(kick, np.ones((12, beats * 20)), frames) == 1


def test_breakdown_drop_and_mix_loops():
    import sys
    sys.path.insert(0, "tests")
    from bench_genres import structured
    from djacked.analysis import structure
    s, bar = structure(structured(), 124.0), 240 / 124
    found = [(round(a / bar), lab) for a, _, lab in s["sections"]]
    for part in [(0, "Intro"), (24, "Breakdown"), (32, "Drop"), (48, "Outro")]:
        assert part in found


def test_mix_loops():
    from djacked.analysis import mix_loops
    bar = 240 / 120
    sections = [(0, 6 * bar, "Intro"), (6 * bar, 40 * bar, "Chorus"), (40 * bar, 45 * bar, "Outro")]
    cues = [[0.1, "Intro"], [6 * bar + 0.1, "Chorus"], [40 * bar + 0.1, "Outro"]]
    loops = mix_loops(cues, sections, [[0.1, 120.0]], [], 45 * bar)
    assert loops == [[0.1, round(0.1 + 4 * bar, 3), "Intro loop"], [round(40 * bar + 0.1, 3), round(44 * bar + 0.1, 3), "Outro loop"]]


def test_filter():
    import pytest
    from djacked.tui.sorting import matches, parse_filter
    t = {"name": "One More Time", "artists": ["Daft Punk"], "album": "Discovery", "bpm": 123, "key": "F#m",
         "camelot": "11A", "camelot_color": None, "features": {}, "playlist": "Classics", "duration": 320}
    assert parse_filter("") is None and parse_filter("   ") is None
    s = parse_filter("daft BPM:120-128 key:10A~ new")
    assert s["bpm"] == (120, 128) and (11, "A") in s["keys"] and (12, "A") not in s["keys"]
    assert matches(s, t, new=True) and not matches(s, t, new=False)  # already done: filtered out by "new"
    assert not matches(parse_filter("bpm:124"), t) and matches(parse_filter("bpm:123"), t)
    assert matches(parse_filter("key:F#m"), t) and not matches(parse_filter("key:8A,9A"), t)
    assert matches(parse_filter("classics"), t)  # the playlist name counts as text too
    assert not matches(parse_filter("cues"), t) and matches(parse_filter("cues"), t, {"cues": [[0, "Intro"]]})
    assert matches(parse_filter("nocues"), t, cues=False)
    assert matches(parse_filter("bpm:124"), t, {"bpm": 124.2})  # the analysed BPM wins, like the bpm column
    with pytest.raises(ValueError):
        parse_filter("bpm:fast")
    with pytest.raises(ValueError):
        parse_filter("key:H")


def test_meter():
    from djacked.analysis import detect_meter, downbeat_phase
    rng = np.random.default_rng(0)
    frames = np.arange(96) * 10

    def chroma(every):  # a new chord every `every` beats, a little noise
        c = rng.random((12, 960)) * 0.05
        for b in range(96):
            chord = (b // every) * 5 % 12
            c[[chord, (chord + 4) % 12, (chord + 7) % 12], b * 10:(b + 1) * 10] += 1
        return c
    assert detect_meter(chroma(3), frames) == 3  # waltz
    assert detect_meter(chroma(4), frames) == 4 and detect_meter(chroma(8), frames) == 4
    assert detect_meter(rng.random((12, 960)), frames) == 4  # no harmonic rhythm: stay 4/4
    assert detect_meter(chroma(3), frames[:20]) == 4  # too short to tell
    assert downbeat_phase(np.ones(96), np.roll(chroma(3), 10, axis=1), frames, beats=3) == 1


def test_waltz_loops():
    from djacked.analysis import mix_loops
    bar = 60 * 3 / 150
    loops = mix_loops([[0.0, "Intro"]], [(0, 4 * bar, "Intro")], [[0.0, 150.0]], [], 60, beats=3)
    assert loops == [[0.0, round(4 * bar, 3), "Intro loop"]]


def test_unreadable_audio_says_why(tmp_path):
    import pytest
    from djacked.analysis import analyse
    bad = tmp_path / "x.mp3"
    bad.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"junk" * 100)
    with pytest.raises(ValueError, match="can't read the audio") as e:
        analyse(bad)
    assert "ffmpeg" not in str(e.value) and "-ar" not in str(e.value)  # a reason, not the command line
    (tmp_path / "e.flac").write_bytes(b"")
    with pytest.raises(ValueError, match="can't read the audio"):
        analyse(tmp_path / "e.flac", measure_loudness=True)


def test_playlist_id():
    import pytest
    from djacked.spotify import playlist_id
    pid = "37i9dQZF1DXcBWIGoYBM5M"
    assert playlist_id(f"https://open.spotify.com/playlist/{pid}?si=x") == pid
    assert playlist_id(f"spotify:playlist:{pid}") == pid and playlist_id(f" {pid} ") == pid and playlist_id("Liked") == "liked"
    with pytest.raises(ValueError, match="track link"):
        playlist_id("https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC")
    with pytest.raises(ValueError, match="not a Spotify playlist"):
        playlist_id("daft punk")


def test_analysis_stops_when_asked(tmp_path):
    import threading
    from djacked.library import analyse_files
    (tmp_path / "a.mp3").write_bytes(b"not audio")
    stop = threading.Event()
    stop.set()
    lib, failed = analyse_files([("a.mp3", {"bpm": None, "name": "a"})], tmp_path, stop=stop)
    assert lib["a.mp3"]["analysis"] is None and failed == []
