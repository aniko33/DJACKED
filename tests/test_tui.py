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
