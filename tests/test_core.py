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
    assert safe("..") == "_" and safe("") == "_" and safe("a/b") == "a_b" and safe("Mr.") == "Mr."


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
    from djacked.tui.app import sort_rows
    rows = [("b.mp3", {"name": "B", "artists": ["x"], "playlist": "Z"}, None),
            ("a.flac", {"name": "A", "artists": ["y"], "playlist": "Y"}, {"cues": [(0, "Intro")]})]
    ext = lambda r: (*r[1:], {"fmt": r[0].rsplit(".")[1]})
    assert [r[0] for r in sort_rows(rows, "fmt", False, ext)] == ["a.flac", "b.mp3"]
    assert [r[0] for r in sort_rows(rows, "playlist", True, ext)] == ["b.mp3", "a.flac"]
    assert [r[0] for r in sort_rows(rows, "cues", False, ext)] == ["a.flac", "b.mp3"]  # no cues = last


def test_camelot_match():
    from djacked.tui.app import camelot_match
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
