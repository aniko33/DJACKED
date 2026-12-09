"""TUI smoke test: tab keys always land on their tab (headless, no network)."""
import asyncio

from textual.widgets import TabbedContent

from djacked.tui.app import DjackedApp
from djacked.util import settings


def test_tab_keys(tmp_path):
    async def run():
        app = DjackedApp(None, str(tmp_path), "mp3", None, 1)
        async with app.run_test(size=(150, 40)) as pilot:
            tabs = app.query_one("#tabs", TabbedContent)
            # 2 then 1 used to bounce back: hiding the Analyzer table moved focus to its playlist list
            for key, want in [("2", "analyzer"), ("1", "downloader"), ("3", "usb"), ("2", "analyzer"), ("3", "usb"),
                              ("1", "downloader")]:
                await pilot.press(key)
                await pilot.pause(0.2)
                assert tabs.active == want, key
    asyncio.run(run())


def fake_tracks(n=12):
    return [{"id": f"id{i}", "name": f"Song {i}" if i % 3 else f"Daft Song {i}", "artists": [f"Artist {i}"], "album": "LP",
             "album_artist": "A", "date": "2024-01-01", "cover": None, "duration": 200.0, "track_number": i, "disc": 1,
             "bpm": 118.0 + i, "key": "Am", "camelot": "8A", "camelot_color": None, "features": {}, "playlist": "PL"}
            for i in range(n)]


def run_app(tmp_path, body, size=(160, 40), vim=False):
    async def run():
        app = DjackedApp(None, str(tmp_path), "mp3", None, 1)
        app.vim = vim
        async with app.run_test(size=size) as pilot:
            app.show("PL", fake_tracks(), False)
            await pilot.pause(0.2)
            await body(app, pilot)
    asyncio.run(run())


def test_filter_and_invert(tmp_path):
    from djacked.tui.widgets import SelTable

    async def body(app, pilot):
        await pilot.press("ctrl+f")
        await pilot.pause(0.2)
        for ch in "daft bpm:120-130":
            await pilot.press("space" if ch == " " else ch)
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert [t["name"] for t in app.tracks] == ["Daft Song 3", "Daft Song 6", "Daft Song 9"]
        assert "filter" in str(app.query_one("#head").render())
        table = app.query_one("#tracks", SelTable)
        table.focus()
        await pilot.press("space", "i")  # select the first, invert -> the other two
        assert table.selected == {1, 2}
        await pilot.press("ctrl+f")
        await pilot.pause(0.2)
        await pilot.press("end", *["backspace"] * 20, "enter")  # empty = everything again; the picks stay picked
        await pilot.pause(0.2)
        assert len(app.tracks) == 12 and {app.tracks[r]["name"] for r in table.selected} == {"Daft Song 6", "Daft Song 9"}
    run_app(tmp_path, body)


def test_bad_filter_is_explained_not_applied(tmp_path):
    async def body(app, pilot):
        await pilot.press("ctrl+f")
        await pilot.pause(0.2)
        for ch in "bpm:fast":
            await pilot.press(ch)
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert "bpm:124" in str(app.screen.query_one("#ferror").render()) and len(app.tracks) == 12
    run_app(tmp_path, body)


def test_vim_keys(tmp_path):
    from djacked.tui.widgets import SelTable

    async def body(app, pilot):
        table = app.query_one("#tracks", SelTable)
        table.focus()
        await pilot.press("5", "j")
        assert table.cursor_row == 5
        await pilot.press("G")
        assert table.cursor_row == 11
        await pilot.press("g", "g")
        assert table.cursor_row == 0
        await pilot.press("3", "G")
        assert table.cursor_row == 2
        await pilot.press("V", "j", "j", "escape")
        assert table.selected == {2, 3, 4} and not table.visual
        await pilot.press("k")
        assert table.cursor_row == 3 and table.selected == {2, 3, 4}  # visual over: moving keeps the picks
        assert app.jobs == 1  # j moved, didn't add parallel downloads
        await pilot.press("g", "t")
        await pilot.pause(0.2)
        assert app.query_one("#tabs", TabbedContent).active == "analyzer"
    run_app(tmp_path, body, vim=True)


def test_refresh_keeps_selection_and_resize_refits(tmp_path):
    from djacked.tui.widgets import SelTable

    async def body(app, pilot):
        table = app.query_one("#tracks", SelTable)
        table.focus()
        await pilot.press("down", "space", "space")  # rows 1 and 2
        app.show("PL", list(reversed(fake_tracks())), False)  # Spotify's fresh copy: new dicts, new order
        await pilot.pause(0.2)
        assert {app.tracks[r]["id"] for r in table.selected} == {"id1", "id2"}
        before = table.columns["title"].width
        await pilot.resize_terminal(230, 40)
        await pilot.pause(0.8)
        assert table.columns["title"].width > before
        assert {app.tracks[r]["id"] for r in table.selected} == {"id1", "id2"}
    run_app(tmp_path, body, size=(130, 40))


def test_usb_copy_and_add_to_m3u(tmp_path):
    """USB tab: C copies the shown songs to a folder (with the playlist), m adds them to an M3U found there."""
    from unittest import mock
    from djacked.tui import usb_tab
    src, stick = tmp_path / "dl", tmp_path / "stick"
    (src / "House").mkdir(parents=True)
    stick.mkdir()
    for n in ("A - x.mp3", "B - y.mp3"):
        (src / "House" / n).write_bytes(b"a" * 50)
    (src / "set.m3u8").write_text("#EXTM3U\n")

    async def run():
        app = DjackedApp(None, str(src), "mp3", None, 1)
        with mock.patch.object(usb_tab, "drives", return_value=[]):
            async with app.run_test(size=(160, 40)) as pilot:
                await pilot.press("3")
                app.open_usb(src)
                await pilot.pause(1.0)
                assert len(app.usb_songs) == 2
                app.action_usb_copy()
                await pilot.pause(0.3)
                await pilot.press("enter")  # "another folder…" (no drives plugged in)
                await pilot.pause(0.3)
                for ch in str(stick):
                    await pilot.press(ch)
                await pilot.press("enter")
                await pilot.pause(1.0)
                assert sorted(p.relative_to(stick).as_posix() for p in stick.rglob("*.mp3")) == ["House/A - x.mp3", "House/B - y.mp3"]
                assert "copied 2" in str(app.query_one("#status").render())
                app.action_usb_add_m3u()
                await pilot.pause(0.3)
                await pilot.press("enter")  # the only M3U: set.m3u8
                await pilot.pause(1.0)
                assert [ln for ln in (src / "set.m3u8").read_text().splitlines() if not ln.startswith("#")] == [
                    "House/A - x.mp3", "House/B - y.mp3"]
    asyncio.run(run())


def test_analyzer_filter_matching_nothing_says_so(tmp_path):
    (tmp_path / "PL").mkdir()
    (tmp_path / "PL" / "A - x.mp3").write_bytes(b"")

    async def run():
        app = DjackedApp(None, str(tmp_path), "mp3", None, 1)
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.press("2")
            await pilot.pause(0.5)
            app.set_filter("atable", "nothing-like-this")
            await pilot.pause(0.2)
            assert not app.installed and "matches the filter" in str(app.query_one("#ainfo").render())
    asyncio.run(run())


def test_bad_playlist_link_is_a_message_not_a_crash(tmp_path):
    async def run():
        app = DjackedApp(None, str(tmp_path), "mp3", None, 1)
        async with app.run_test(size=(140, 40)) as pilot:
            app.load_sources(["https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC"])
            await pilot.pause(0.5)
            assert app.is_running and not app.loading and "track link" in str(app.query_one("#status").render())
    asyncio.run(run())


def test_settings_refuses_a_file_as_download_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "song.mp3").write_bytes(b"x")

    async def run():
        app = DjackedApp(None, str(tmp_path), "mp3", None, 1)
        async with app.run_test(size=(150, 40)) as pilot:
            await pilot.press("equals_sign")
            await pilot.pause(0.3)
            app.screen.query_one("#sout").value = str(tmp_path / "song.mp3")
            app.screen.query_one("#save").press()
            await pilot.pause(0.3)
            assert type(app.screen).__name__ == "SettingsScreen"
            assert "is a file" in str(app.screen.query_one("#spath").render())
    asyncio.run(run())


def test_settings_export_folder_must_be_a_folder(tmp_path, monkeypatch):
    """An existing folder is the normal export setting (rekordbox.xml goes inside it); a file is refused."""
    import djacked.util as util
    (tmp_path / "usb").mkdir()
    (tmp_path / "song.mp3").write_bytes(b"x")

    async def run():
        app = DjackedApp(None, str(tmp_path), "mp3", None, 1)
        async with app.run_test(size=(150, 40)) as pilot:
            await pilot.press("equals_sign")
            await pilot.pause(0.3)
            app.screen.query_one("#sexport").value = str(tmp_path / "song.mp3")
            app.screen.query_one("#save").press()
            await pilot.pause(0.3)
            assert "is a file" in str(app.screen.query_one("#spath").render())
            app.screen.query_one("#sexport").value = str(tmp_path / "usb")
            app.screen.query_one("#save").press()
            await pilot.pause(0.3)
            assert type(app.screen).__name__ != "SettingsScreen"
            assert util.settings()["export"] == str(tmp_path / "usb")
    asyncio.run(run())


def footer_keys(app):
    return {k for k, b in app.screen.active_bindings.items() if b.binding.show and b.enabled}


def test_vim_mode_shows_the_keys_that_work(tmp_path):
    """Vim mode: h/l/j move, so the footer and help show ? and L; digits don't switch tabs, gt does (empty table too)."""
    async def body(app, pilot):
        assert {"question_mark", "L"} <= footer_keys(app) and not {"h", "l"} & footer_keys(app)
        await pilot.press("question_mark")
        await pilot.pause(0.2)
        assert type(app.screen).__name__ == "HelpScreen" and "gt · gT" in str(app.screen.query("Static")[0].render())
        await pilot.press("escape", "h", "j", "2")
        await pilot.pause(0.2)
        assert type(app.screen).__name__ == "Screen" and app.jobs == 1
        assert app.query_one("#tabs", TabbedContent).active == "downloader"
        app.query_one("#atable").focus()  # an empty table
        await pilot.press("g", "t")
        await pilot.pause(0.2)
        assert app.query_one("#tabs", TabbedContent).active != "downloader"
    run_app(tmp_path, body, vim=True)


def test_standard_mode_footer(tmp_path):
    async def body(app, pilot):
        assert {"h", "l"} <= footer_keys(app) and not {"question_mark", "L"} & footer_keys(app)
        await pilot.press("question_mark")  # still works, just not in the footer
        await pilot.pause(0.2)
        assert type(app.screen).__name__ == "HelpScreen"
    run_app(tmp_path, body, vim=False)


def test_reanalysis_asks_and_export_never_reanalyses(tmp_path):
    from djacked.analysis import VERSION
    t = {"name": "x", "artists": ["a"], "bpm": 0, "key": "", "features": {}}
    runs = []

    async def run():
        app = DjackedApp(None, str(tmp_path), "mp3", None, 1)
        async with app.run_test(size=(150, 40)) as pilot:
            app.start_analysis = lambda rows, xml, force, scope: runs.append((rows, xml))
            app.installed = [("a.mp3", t, None), ("b.mp3", t, {"version": VERSION}), ("c.mp3", t, {"version": 1})]
            app.action_export()  # x: only the export picker, no re-analysis question (analyse_files(old=False))
            await pilot.pause(0.2)
            assert type(app.screen).__name__ == "ExportScreen"
            await pilot.press("down", "down", "down", "down", "space", "enter")  # tick the DJACKED profile
            await pilot.pause(0.2)
            assert runs.pop() == ([0, 1, 2], ["rekordbox", "traktor", "m3u", "profile"])
            assert type(app.screen).__name__ == "Screen" and settings()["exports"][-1] == "profile"
            for answer, want in (("n", [0]), ("y", [0, 2])):  # c.mp3 is old: asked; a.mp3 has none: always done
                app.action_analyse()
                await pilot.pause(0.2)
                assert type(app.screen).__name__ == "ConfirmScreen"
                await pilot.press(answer)
                await pilot.pause(0.2)
                assert runs.pop() == (want, False)
            app.installed = [("b.mp3", t, {"version": VERSION})]
            app.action_analyse()  # all current: A means do them again, after a yes
            await pilot.pause(0.2)
            await pilot.press("n")
            assert not runs
    asyncio.run(run())
