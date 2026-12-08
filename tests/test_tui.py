"""TUI smoke test: tab keys always land on their tab (headless, no network)."""
import asyncio

from textual.widgets import TabbedContent

from djacked.tui.app import DjackedApp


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
