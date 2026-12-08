"""The Textual app: Downloader tab (browse, load, download) and Analyzer tab (installed songs, analyse, export)."""
import io
import json
import logging
import os
import re
import sys
import threading
from pathlib import Path

import requests
from PIL import Image as PILImage
from rich.markup import escape
from rich.text import Text
from textual import work
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Input, ProgressBar, Static, TabbedContent, TabPane
from textual_image.renderable import Image as AutoRenderable
from textual_image.renderable.sixel import Image as SixelRenderable
from textual_image.renderable.tgp import Image as TGPRenderable
from textual_image.widget import Image as CoverImage  # must be imported before the app starts (terminal probe)

from ..analysis import VERSION
from ..config import FEATURES, FORMATS, SECTION_COLORS, SECTION_TAGS
from ..download import download, repick
from ..features import add_features
from ..library import analyse_files, duplicates, installed, remove_duplicates
from ..logs import log
from ..rekordbox import write_rekordbox
from ..spotify import load, my_playlists, playlist_id
from ..tracks import best_key, track_file, track_label
from ..usb import drives, scan, song_info
from ..util import Control, Stopped, cache_get, cache_put, cues_text, mmss, safe, save_settings, settings, xml_path
from .clipboard import clip_get, clip_set
from .screens import ChooseScreen, ConfirmScreen, DupesScreen, HelpScreen, FormatMenu, LoginScreen, QuitScreen, SettingsScreen, plural
from .theme import ACCENT, DIM, STATUS, cam_cell, cue_tags, feat_cell, meter, pct
from .widgets import SelTable


FEATURE_KEYS = {short: name for name, short in FEATURES}


def sort_value(col, t, a=None, extra=None):
    """Sort value of one column for a track (+ its analysis, + table-only columns in extra); None = unknown (listed last)."""
    if extra and col in extra:
        return extra[col]
    if col == "bpm":
        return (a or {}).get("bpm") or t["bpm"]
    if col in ("key", "cam"):  # Camelot wheel order 1A 1B 2A …, so neighbours on the wheel sit together
        m = re.match(r"(\d+)([AB])$", getattr(cam_cell(t, a), "plain", ""))
        return (int(m[1]), m[2]) if m else None
    if col == "time":
        return t["duration"] or None
    if col in FEATURE_KEYS:  # ReccoBeats, else the analysis' estimate (same as the cell shows)
        v = (t.get("features") or {}).get(FEATURE_KEYS[col])
        return v if v is not None else ((a or {}).get("features") or {}).get(FEATURE_KEYS[col])
    if col in ("title", "artist"):
        return (t["name"] if col == "title" else ", ".join(t["artists"])).casefold() or None
    if col in ("pl", "playlist"):
        return (t.get("playlist") or "").casefold() or None
    if col == "cues":
        return len(a["cues"]) if a and a.get("cues") else None
    return None


def camelot_match(a, b):
    """Camelot keys (number, letter) that mix: same number (incl. relative major/minor) or ±1 with the same letter."""
    return a[0] == b[0] or (a[1] == b[1] and (a[0] - b[0]) % 12 in (1, 11))


def sort_rows(items, col, reverse, track):
    """items sorted by column col (track(item) -> (t, a, extra)); stable, unknown values last in both directions."""
    vals = [(sort_value(col, *track(x)), x) for x in items]
    known = sorted((p for p in vals if p[0] is not None), key=lambda p: p[0], reverse=reverse)
    return [x for _, x in known] + [x for v, x in vals if v is None]


def short(path):
    """A path as short as possible for titles: relative to the current folder, else with ~ for home."""
    path = Path(path).expanduser().resolve()
    for base, prefix in ((Path.cwd(), ""), (Path.home(), "~" + os.sep)):
        try:
            return prefix + str(path.relative_to(base)) if path != base else (prefix.rstrip(os.sep) or ".")
        except ValueError:
            continue
    return str(path)


SPOTIFY_LINK = re.compile(r"open\.spotify\.com/.*playlist/|spotify:playlist:|^liked$", re.I)


# Cover art only where the terminal has a real image protocol (Kitty/Sixel); no block-art fallback.
GRAPHICS = AutoRenderable in (TGPRenderable, SixelRenderable)


class DjackedApp(App):
    """Main window: a Downloader and an Analyzer tab over a shared status bar."""
    TITLE = "djacked"
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{ background: #0c0c0c; color: #c6c6c6; }}
    * {{ scrollbar-size-vertical: 1; scrollbar-background: #0c0c0c; scrollbar-color: #303030; }}
    #head {{ height: 1; padding: 0 1; background: #141414; color: {ACCENT}; text-style: bold; }}

    #deck {{ height: 8; background: #0c0c0c; border: solid #303030; border-title-color: #808080; padding: 0 1; }}
    #cover {{ width: 12; height: 6; margin-right: 2; }}
    #deckinfo {{ width: 1fr; height: 6; }}

    #toolbar {{ height: 1; margin-top: 1; }}
    #source {{ border: none; height: 1; padding: 0 1; width: 1fr; background: #141414; color: #e4e4e4; }}
    #source:focus {{ background: #1c1c1c; }}
    #source > .input--placeholder {{ color: {DIM}; }}
    #fmt {{ width: auto; padding: 0 1; background: #262626; color: #e4e4e4; margin-left: 1; }}
    #fmt:hover {{ background: #303030; }}

    #tabs {{ height: 1fr; }}
    #tabs > ContentSwitcher {{ height: 1fr; }}
    TabPane {{ padding: 0; height: 1fr; }}
    Tabs {{ background: #0c0c0c; }}
    #main {{ height: 1fr; }}
    #ainfo {{ height: auto; max-height: 10; background: #0c0c0c; border: solid #303030; border-title-color: #808080; padding: 0 1; }}
    #atable {{ height: 1fr; }}
    #usbbar {{ height: 1; margin-top: 1; }}
    #usbpath {{ border: none; height: 1; padding: 0 1; width: 1fr; background: #141414; color: #e4e4e4; }}
    #usbpath:focus {{ background: #1c1c1c; }}
    #usbpath > .input--placeholder {{ color: {DIM}; }}
    #usbmain {{ height: 1fr; }}
    #usbleft {{ width: 36; }}
    #drives {{ height: auto; max-height: 10; }}
    #usblists {{ height: 1fr; }}
    #usbsongs {{ width: 1fr; }}
    SelTable {{ background: #0c0c0c; border: solid #303030; border-title-color: #808080; }}
    SelTable:focus {{ border: solid {ACCENT}; border-title-color: {ACCENT}; }}
    SelTable > .datatable--header {{ background: #141414; color: #808080; text-style: none; }}
    SelTable > .datatable--cursor {{ background: #1d3b53; color: #ffffff; }}
    SelTable > .datatable--hover {{ background: #141414; }}
    #playlists {{ width: 30; overflow-x: hidden; }}
    #tracks {{ width: 1fr; }}

    #bottom {{ height: 1; padding: 0 1; background: #141414; }}
    #bar {{ width: 30; display: none; }}
    #bar.busy {{ display: block; }}
    #bar Bar > .bar--bar {{ color: {ACCENT}; background: #303030; }}
    #bar Bar > .bar--complete {{ color: {ACCENT}; }}
    #status {{ width: 1fr; color: #9e9e9e; padding-left: 1; }}
    Footer {{ background: #0c0c0c; }}
    """
    BINDINGS = [
        Binding("1", "tab('downloader')", "downloader", show=False),
        Binding("2", "tab('analyzer')", "analyzer", show=False),
        Binding("3", "tab('usb')", "usb manager", show=False),
        # footer = the few keys of the main flow, in order of importance (after the table's space/a/esc);
        # stop and login only show when they apply. Everything else is listed in the help (h).
        Binding("d", "download", "download"),
        Binding("D", "stop", "stop"),
        Binding("/", "focus_source", "url"),
        Binding("/", "focus_usbpath", "path"),
        Binding("r", "usb_rescan", "rescan"),
        Binding("u", "usb_default", "use as default folder"),
        Binding("A", "analyse", "analyse"),
        Binding("x", "export", "export xml"),
        Binding("s", "sort(1)", "sort"),
        Binding("f", "cycle_format(1)", "format"),
        Binding("l", "login", "login"),
        Binding("h", "help", "help"),
        Binding("q", "ask_quit", "quit"),
        Binding("p", "repick", "re-pick source", show=False),
        Binding("X", "dedupe", "remove duplicates", show=False),
        Binding("n", "select_new", "select new", show=False),
        Binding("n", "select_unanalysed", "select not analysed", show=False),
        Binding("c", "select_harmonic", "select harmonic", show=False),
        Binding("S", "sort(-1)", "sort back", show=False),
        Binding("left_square_bracket", "direction(False)", "ascending", show=False),
        Binding("right_square_bracket", "direction(True)", "descending", show=False),
        Binding("ctrl+s", "unsort", "unsort", show=False),
        Binding("F", "cycle_format(-1)", "format back", show=False),
        Binding("j", "jobs(1)", "parallel", show=False),
        Binding("J", "jobs(-1)", "fewer parallel", show=False),
        Binding("equals_sign", "settings", "settings", show=False),
        Binding("ctrl+c", "ctrl_c", "quit", priority=True, show=False),
        Binding("ctrl+v", "paste", "paste", priority=True, show=False),
    ]

    DOWNLOADER = {"download", "stop", "cycle_format", "jobs", "login", "focus_source", "select_new"}
    ANALYZER = {"analyse", "export", "repick", "dedupe", "select_unanalysed"}
    USB = {"focus_usbpath", "usb_rescan", "usb_default"}

    def check_action(self, action, parameters):
        """Each tab only shows (and runs) its own keys; stop only while downloading, login only as a guest."""
        if action == "stop" and not self.ctl:
            return False
        if action == "login" and self.login:
            return False
        for name, actions in (("downloader", self.DOWNLOADER), ("analyzer", self.ANALYZER), ("usb", self.USB)):
            if action in actions:
                try:
                    return self.query_one("#tabs", TabbedContent).active == name
                except Exception:  # not composed yet
                    return True
        return True

    def action_tab(self, name):
        self.query_one("#tabs", TabbedContent).active = name

    def on_tabbed_content_tab_activated(self, event):
        self.refresh_bindings()
        if event.pane.id == "analyzer":
            self.refresh_analyzer()
            self.query_one("#atable", SelTable).focus()
        elif event.pane.id == "usb":
            self.refresh_drives()
            self.query_one("#usbsongs" if self.usb_root else "#drives", SelTable).focus()
            self.head()
            if self.usb_root:
                self.say(f"{short(self.usb_root)} · ↑↓ in the playlists shows their songs · enter on a drive or / opens another")
        else:
            self.say(self.idle_message())
        self.head()

    def __init__(self, source, out, fmt, login, jobs):
        super().__init__()
        self.source, self.out = source, out  # playlist given on the command line (or None), output folder
        self.login, self.fmt, self.jobs = login, fmt, jobs
        self.tracks, self.title_, self.library = [], "", []
        self.on_disk = set()  # id() of collection tracks whose file exists
        self.loading, self.ctl, self.exporting = False, None, False
        self.lib = {}  # djacked-library.json: analysis (grid + cues) per downloaded file
        self.fetch_gen = 0  # bumped per playlist load; a slower, older load must not overwrite a newer one
        self.installed = []  # analyzer rows as shown (sorted): (file key, track, analysis)
        self.ainstalled = []  # the same rows in folder order
        self.covers = {}  # url -> PIL image
        self.multi = False  # several playlists loaded (adds a playlist column)
        self.order = []  # collection in playlist order (self.tracks is the sorted view the table shows)
        self.sort = {"tracks": None, "atable": None, "usbsongs": None}  # table id -> (column key, descending) or None
        # USB Manager: drives shown, open drive/folder, its playlists, songs of the open playlist (sorted view + order)
        self.drive_rows, self.usb_root, self.usb_lists, self.usb_songs, self.usb_order = [], None, [], [], []
        self.usb_meta, self.usb_gen = {}, 0  # song_info per path (tags are slow on USB sticks); stale-worker guard

    def compose(self):
        yield Static(id="head")
        with TabbedContent(id="tabs", initial="downloader"):
            with TabPane("1 Downloader", id="downloader"):
                with Horizontal(id="deck"):
                    if GRAPHICS:
                        yield CoverImage(id="cover")
                    yield Static(id="deckinfo")
                with Horizontal(id="toolbar"):
                    yield Input(self.source or "", placeholder="› playlist url / id / liked   (enter = load)", id="source")
                    yield Static(id="fmt")
                with Horizontal(id="main"):
                    yield SelTable(id="playlists", show_header=False)
                    yield SelTable(id="tracks")
            with TabPane("2 Analyzer", id="analyzer"):
                yield Static(id="ainfo")
                yield SelTable(id="atable")
            with TabPane("3 USB Manager", id="usb"):
                with Horizontal(id="usbbar"):
                    yield Input(placeholder="› drive or folder path   (enter = open)", id="usbpath")
                with Horizontal(id="usbmain"):
                    with Vertical(id="usbleft"):
                        yield SelTable(id="drives", show_header=False)
                        yield SelTable(id="usblists", show_header=False)
                    yield SelTable(id="usbsongs")
        with Horizontal(id="bottom"):
            yield ProgressBar(id="bar", show_eta=False)
            yield Static(id="status")
        yield Footer()

    def on_mount(self):
        self.query_one("#playlists", SelTable).add_column("playlist", key="name")
        self.query_one("#drives", SelTable).add_column("drive", key="name")
        self.query_one("#usblists", SelTable).add_column("playlist", key="name")
        self.setup_columns(multi=False)
        self.query_one("#deck").border_title = "deck"
        self.query_one("#ainfo").border_title = "track"
        self.render_format()
        self.render_deck(None)
        self.refresh_login()
        if self.source:
            self.load_sources([self.source])
        else:
            self.say(self.idle_message())

    def text_widths(self, fixed, panes=0):
        """Title/artist column widths: what the window leaves after the fixed columns (60/40 split).
        shortcut: computed when a table is filled, not on resize; reload the playlist / revisit the tab to refit."""
        free = max(40, self.size.width - panes - fixed)
        return min(60, max(24, free * 6 // 10)), min(40, max(16, free * 4 // 10))

    def col(self, table, label, key, width=None):
        """Add a column; the sorted one gets ▲/▼."""
        s = self.sort[table.id]
        if s and s[0] == key:
            label = f"{label} {'▼' if s[1] else '▲'}"
        table.add_column(label, key=key, width=width)

    def setup_columns(self, multi):
        """Collection columns; ✔ = on disk; a 'playlist' column appears when several playlists are loaded."""
        table = self.query_one("#tracks", SelTable)
        table.clear(columns=True)
        title_w, artist_w = self.text_widths(70 + (18 if multi else 0), panes=34)
        self.col(table, "#", "n")
        self.col(table, "✔", "st", 4)
        self.col(table, "title", "title", title_w)
        self.col(table, "artist", "artist", artist_w)
        if multi:
            self.col(table, "playlist", "pl", 16)
        for col in ("bpm", "key", "cam", "time"):
            self.col(table, col, col)
        for _, abbr in FEATURES:
            self.col(table, abbr, abbr)
        table.border_title = "collection"

    # --- small helpers ---
    def say(self, text):
        """Status line (also logged with --log)."""
        log.info(text)
        self.query_one("#status", Static).update(Text(text))

    def notify(self, message, *args, **kw):
        """Textual toast, also logged with --log."""
        log.log(logging.WARNING if kw.get("severity") in ("warning", "error") else logging.INFO, "notify: %s", message)
        return super().notify(message, *args, **kw)

    def idle_message(self):
        """What to do next, for the status line when nothing is running."""
        if not self.tracks:
            return ("pick a playlist in the browser (enter) or paste a link (/)" if self.login
                    else "paste a public playlist link (/), or press l to log in for your own playlists")
        return "space select · d downloads the selection (or asks before downloading everything)"

    def busy(self, on):
        """Progress bar only while a download/analysis runs."""
        self.query_one("#bar", ProgressBar).set_class(on, "busy")

    def head(self):
        """Top line for the active tab: what is loaded/installed, selection, running job, account."""
        try:
            tab = self.query_one("#tabs", TabbedContent).active
        except Exception:
            tab = "downloader"
        who = "● logged in" if self.login else "○ guest · l to log in"
        state = ("  ‖ paused · d resume · D stop" if self.ctl.paused else "  ▸ downloading · d pause · D stop") if self.ctl else ""
        if self.exporting:
            state = "  ▸ analysing"
        if tab == "usb":
            sel = self.query_one("#usbsongs", SelTable).selection_info()
            info = (f" · usb · {short(self.usb_root)} · {len(self.usb_lists) - 1} playlists · {len(self.usb_lists[0][1])} songs"
                    if self.usb_root and self.usb_lists else " · usb · pick a drive or type a folder (/)") + (f" · {sel}" if sel else "")
        elif tab == "analyzer":
            done = sum(1 for *_, a in self.installed if a)
            sel = self.query_one("#atable", SelTable).selection_info()
            info = f" · analyzer · {len(self.installed)} installed · {done} analysed" + (f" · {sel}" if sel else "")
        else:
            info = ""
            if self.tracks:
                info = f" · {self.title_} · {len(self.tracks)} tracks · {len(self.on_disk)} on disk"
            sel = self.query_one("#tracks", SelTable).selection_info()
            info += f" · {sel}" if sel else ""
        self.query_one("#head", Static).update(f"djacked{info}[#f0c674]{state}[/]   [{DIM}]{who}[/]")
        # stop/login come and go in the footer; head() also runs on every selection change, and refreshing the bindings
        # rebuilds the footer, so only when they change
        if (shown := (bool(self.ctl), bool(self.login))) != getattr(self, "footer_state", None):
            self.footer_state = shown
            self.refresh_bindings()

    def on_sel_table_changed(self, event):
        if event.table.id in ("tracks", "atable", "usbsongs"):
            self.head()
        elif event.table.id == "playlists":
            n = len(event.table.selected)
            event.table.border_title = f"browser · {n} sel · ⏎ load" if n else f"browser · {len(self.library)}"

    def render_format(self, announce=False):
        """Format button (click = menu with tips); announce = show the format's tip in the status line."""
        label, tip = FORMATS[self.fmt]
        self.query_one("#fmt", Static).update(f"format [b]{label}[/] ▾  [{DIM}]×{self.jobs} parallel[/]")
        if announce:
            self.say(f"{label}: {tip}")

    def current(self):
        """The track under the collection cursor, or None."""
        table = self.query_one("#tracks", SelTable)
        return self.tracks[table.cursor_row] if self.tracks and table.row_count else None

    # --- account / browser ---
    def refresh_login(self):
        """Rebuild the browser after a login/logout (guest: a hint instead of playlists)."""
        box = self.query_one("#playlists", SelTable)
        box.clear()
        box.reset()
        self.library = []
        self.head()
        if self.login:
            box.border_title = "browser · loading"
            self.load_library()
        else:
            box.add_row(Text("press l to log in", DIM))
            box.add_row(Text("and browse your playlists", DIM))
            box.border_title = "browser"
            self.say("guest: public playlists only")

    @work(thread=True, exclusive=True, group="library")
    def load_library(self):
        """Fill the browser with the user's playlists: cached copy first, then Spotify."""
        box = self.query_one("#playlists", SelTable)

        def fill(rows):
            self.library = rows
            box.clear()
            for name, uri in rows:
                box.add_row(name, key=uri)
            box.border_title = f"browser · {len(rows)}"
        if cached := cache_get("library"):  # shown at once, then refreshed from Spotify
            self.call_from_thread(fill, cached)
        try:
            rows = [[name, uri] for name, uri in my_playlists(self.login)]
            cache_put("library", rows)
            if rows != cached:
                self.call_from_thread(fill, rows)
        except Exception as e:
            log.exception("library load failed")
            self.call_from_thread(setattr, box, "border_title", "browser · failed")
            hint = " · your spotify login may have expired: press l to log in again" if "json" in str(e).lower() else ""
            self.call_from_thread(self.say, f"could not read your library: {e}{hint}")

    def action_login(self):
        self.push_screen(LoginScreen(), self.login_done)

    def login_done(self, result):
        """LoginScreen result: a login, "logout", or None (cancelled)."""
        if result == "logout":
            self.login = None
            self.say("logged out")
        elif result:
            self.login = result
            self.say("logged in")
        else:
            return
        self.refresh_login()

    def apply_settings(self, cfg, saved="settings saved"):
        """Save the settings dict and switch to its format / download folder (unless a job is running)."""
        if not cfg:
            return
        save_settings(cfg)
        self.fmt = cfg["format"]
        self.render_format()
        if cfg["out"] != self.out:
            if self.ctl or self.exporting:
                self.notify("saved; the new download folder applies after the running job (restart)", severity="warning")
                return
            self.out = cfg["out"]
            if self.tracks:
                self.show(self.title_, self.tracks, self.multi)  # ✔ marks for the new folder
            if self.query_one("#tabs", TabbedContent).active == "analyzer":
                self.refresh_analyzer()
            if self.query_one("#tabs", TabbedContent).active == "usb":
                self.refresh_drives()
        self.say(saved)

    def action_settings(self):
        self.push_screen(SettingsScreen(self.fmt, self.out), self.apply_settings)

    def on_data_table_row_selected(self, event):  # enter (or click on the highlighted row)
        if event.data_table.id == "drives" and 0 <= event.cursor_row < len(self.drive_rows):
            self.open_usb(self.drive_rows[event.cursor_row])
            return
        if event.data_table.id != "playlists" or not self.library:
            return
        box = event.data_table
        rows = sorted(box.selected) or [box.cursor_row]
        self.load_sources([self.library[r][1] for r in rows])

    def on_input_submitted(self, event):
        if event.input.id == "source" and event.value.strip():
            self.load_sources([event.value.strip()])
        elif event.input.id == "usbpath" and event.value.strip():
            path = Path(event.value.strip()).expanduser().resolve()  # also "E:" -> "E:\\" on Windows
            if path.is_dir():
                self.open_usb(path)
            else:
                self.say(f"not a folder: {event.value.strip()}")

    def action_focus_source(self):
        self.query_one("#source", Input).focus()

    def action_jobs(self, step):
        if self.ctl:
            self.notify("change parallel downloads before starting (or after D)", severity="warning")
            return
        self.jobs = max(1, min(8, self.jobs + step))
        self.render_format()
        self.say(f"{self.jobs} parallel downloads" + (" (more may get you rate-limited by YouTube)" if self.jobs > 4 else ""))

    def action_cycle_format(self, step):
        names = list(FORMATS)
        self.fmt = names[(names.index(self.fmt) + step) % len(names)]
        self.render_format(announce=True)

    def on_click(self, event):
        if event.widget is not None and event.widget.id == "fmt":
            r = event.widget.region

            def picked(name):
                if name:
                    self.fmt = name
                    self.render_format(announce=True)
            self.push_screen(FormatMenu(self.fmt, r.right, r.bottom), picked)

    # --- load playlists + features ---
    def load_sources(self, sources):
        """Load one or more playlists into the collection (ignored while a load or download runs)."""
        if self.loading:
            return
        if self.ctl:
            self.notify("stop the download first (D)", severity="warning")
            return
        self.loading = True
        self.fetch_gen += 1
        self.fetch(sources, self.fetch_gen)

    def show_loaded(self, results):
        """results = [[playlist name, tracks], ...] for one or more loaded playlists."""
        names = [name for name, _ in results]
        self.show(names[0] if len(names) == 1 else f"{len(names)} playlists",
                  [t for _, part in results for t in part], len(names) > 1)

    @work(thread=True)
    def fetch(self, sources, gen):
        """Worker: show the cached playlists at once, then re-read Spotify and redraw only if they changed."""
        keys = [f"playlist-{safe(playlist_id(src))}" for src in sources]
        cached = [cache_get(k) for k in keys]
        if all(cached):  # show the cached copy at once; Spotify is checked in the background
            self.call_from_thread(self.show_loaded, cached)
            self.loading = False  # usable now (a newer load wins: see gen)
        try:
            fresh = []
            for i, src in enumerate(sources, 1):
                self.call_from_thread(self.say, f"{'checking' if all(cached) else 'reading'} playlist {i}/{len(sources)} on spotify…")
                fresh.append(list(load(src, self.login)))
            self.call_from_thread(self.say, "fetching dj audio features…")
            add_features([t for _, part in fresh for t in part])
            fresh = json.loads(json.dumps(fresh))  # same shape as the cached copy, so == compares content
            for k, res in zip(keys, fresh):
                cache_put(k, res)
            if gen != self.fetch_gen:
                pass  # another playlist was loaded meanwhile
            elif fresh == cached:
                self.call_from_thread(self.say, "up to date with spotify")
            elif all(cached) and (self.ctl or self.exporting):
                self.call_from_thread(self.say, "playlist changed on spotify · reload it after the current job")
            else:
                self.call_from_thread(self.show_loaded, fresh)
                if all(cached):
                    self.call_from_thread(self.say, "updated from spotify")
        except Exception as e:
            log.exception("playlist load failed: %s", sources)
            self.call_from_thread(self.say, f"error: {e}" + (" · showing the cached copy" if all(cached) else ""))
        if gen == self.fetch_gen:
            self.loading = False

    def show(self, title, tracks, multi):
        """Fill the collection table; ✔ marks tracks already on disk."""
        self.title_, self.order, self.multi = title, tracks, multi
        # kept beside the tracks, not in them: they're also the cached copy
        self.on_disk = {id(t) for t in tracks if track_file(self.out, t)}
        self.fill_tracks()
        self.head()
        self.say(self.idle_message())
        self.query_one("#tracks", SelTable).focus()

    def fill_tracks(self, keep=(), cursor=None):
        """(Re)build the collection rows in the current sort; keep = tracks to leave selected, cursor = track to land on."""
        s = self.sort["tracks"]
        pos = {id(t): i for i, t in enumerate(self.order)}
        self.tracks = (sort_rows(self.order, *s, lambda t: (t, None, {"n": pos[id(t)], "st": int(id(t) in self.on_disk)}))
                       if s else list(self.order))
        self.setup_columns(self.multi)
        table = self.query_one("#tracks", SelTable)
        table.reset()
        for i, t in enumerate(self.tracks):
            f = t["features"]
            cells = [str(pos[id(t)] + 1), STATUS["ok"] if id(t) in self.on_disk else "", t["name"], ", ".join(t["artists"])]
            table.add_row(*cells, *([t["playlist"]] if self.multi else []), str(round(t["bpm"])) if t["bpm"] else "-",
                          t["key"] or "-", cam_cell(t), mmss(t["duration"]), *(pct(f.get(k)) for k, _ in FEATURES), key=str(i))
        table.border_title = f"collection · {self.title_} · ✔ {len(self.on_disk)}/{len(self.tracks)} on disk"
        self.restore(table, [i for i, t in enumerate(self.tracks) if id(t) in keep],
                     next((i for i, t in enumerate(self.tracks) if t is cursor), None))

    def restore(self, table, rows, cursor):
        """Selection + cursor after a rebuild."""
        if rows:
            table.selected = table.base = set(rows)
            table.changed()
        if cursor is not None:
            table.move_cursor(row=cursor)

    # --- sorting (both tables) ---
    def on_data_table_header_selected(self, event):  # click any column header: sort by it, again = reverse
        if event.data_table.id in self.sort:
            s, col = self.sort[event.data_table.id], event.column_key.value
            self.apply_sort(event.data_table.id, (col, not s[1]) if s and s[0] == col else (col, False))

    # --- quick selects (replace the selection) ---
    def select_rows(self, tid, rows, what):
        table = self.query_one(f"#{tid}", SelTable)
        table.selected = table.base = set(rows)
        table.changed()
        self.say(f"selected {len(rows)} {what}" + (" · esc clears" if rows else ""))

    def action_select_new(self):
        """n (Downloader): every track not on disk yet."""
        self.select_rows("tracks", [i for i, t in enumerate(self.tracks) if id(t) not in self.on_disk], "tracks not on disk")

    def action_select_unanalysed(self):
        """n (Analyzer): every song not analysed (or analysed by an older version)."""
        self.select_rows("atable", [i for i, (_, _, a) in enumerate(self.installed) if (a or {}).get("version") != VERSION],
                         "songs not analysed")

    def action_select_harmonic(self):
        """c: tracks that mix harmonically with the one under the cursor (Camelot: same number, or ±1 same letter)."""
        tid = self.sort_tid()
        rows = {"tracks": [(t, None) for t in self.tracks], "usbsongs": [(t, None) for t in self.usb_songs]}.get(
            tid) or [(t, a) for _, t, a in self.installed]
        cur = self.query_one(f"#{tid}", SelTable).cursor_row
        if not 0 <= cur < len(rows):
            return
        here = sort_value("cam", *rows[cur])
        if not here:
            self.say("this track has no key: nothing to match")
            return
        self.select_rows(tid, [i for i, r in enumerate(rows) if (k := sort_value("cam", *r)) and camelot_match(here, k)],
                         f"tracks that mix with {here[0]}{here[1]} (same number, or ±1 same letter)")

    def sort_tid(self):
        return {"analyzer": "atable", "usb": "usbsongs"}.get(self.query_one("#tabs", TabbedContent).active, "tracks")

    def action_sort(self, step):
        """s / S: sort by the next / previous column (after #), ascending."""
        tid = self.sort_tid()
        cols = [c.value for c in self.query_one(f"#{tid}", SelTable).columns][1:]
        if not cols:  # nothing loaded yet
            return
        cur = (self.sort[tid] or (None,))[0]
        nxt = cols[(cols.index(cur) + step) % len(cols)] if cur in cols else cols[0 if step > 0 else -1]
        self.apply_sort(tid, (nxt, False))

    def action_direction(self, descending):
        """[ ascending / ] descending, for the sorted column (unsorted: the # column)."""
        tid = self.sort_tid()
        table = self.query_one(f"#{tid}", SelTable)
        if table.columns:
            col = (self.sort[tid] or (next(iter(table.columns)).value,))[0]
            if self.sort[tid] != (col, descending):
                self.apply_sort(tid, (col, descending))

    def action_unsort(self):
        """ctrl+s: back to # order."""
        self.apply_sort(self.sort_tid(), None)

    def action_help(self):
        self.push_screen(HelpScreen())

    def apply_sort(self, tid, sort):
        """Re-sort one table, keeping its selection and the row under the cursor."""
        if {"tracks": self.ctl, "atable": self.exporting}.get(tid):  # running jobs address rows by position
            self.say("sorting waits until the running job is finished")
            return
        table = self.query_one(f"#{tid}", SelTable)
        rows = {"tracks": self.tracks, "atable": self.installed, "usbsongs": self.usb_songs}[tid]
        if not rows:
            return
        cursor = rows[table.cursor_row] if 0 <= table.cursor_row < len(rows) else None
        self.sort[tid] = sort
        if tid == "tracks":
            self.fill_tracks({id(rows[r]) for r in table.selected}, cursor)
        elif tid == "usbsongs":
            self.fill_usb_songs({id(rows[r]) for r in table.selected}, cursor)
        else:
            self.fill_analyzer({rows[r][0] for r in table.selected}, cursor and cursor[0])
        names = {"key": "key (Camelot)", "cam": "key (Camelot)", "st": "on disk", "pl": "playlist", "n": "#",
                 **{short: name for name, short in FEATURES}}
        self.say(f"sorted by {names.get(sort[0], sort[0])} {'▼' if sort[1] else '▲'} · s/S next/previous column · [ ▲ ] ▼ · ctrl+s # order"
                 if sort else "in # order")

    # --- USB Manager: drives / any folder → playlists (folders, M3U) → songs ---
    def refresh_drives(self):
        """List mounted external drives, plus the download folder (to look at your own library the same way)."""
        table = self.query_one("#drives", SelTable)
        found = drives()
        self.drive_rows = [p for _, p, _ in found] + [Path(self.out)]
        table.clear()
        table.reset()
        for label, _, usage in found:
            table.add_row(Text.assemble((label, "bold"), "  ", (usage, DIM)))
        table.add_row(Text.assemble(("⌂ ", DIM), short(self.out), ("  download folder", DIM)))
        table.border_title = f"drives · {len(found)}" if found else "drives · none plugged in"
        if not self.usb_root:
            self.say(("enter opens a drive · / types any folder (a mounted SD card, another disk…)" if found else
                      "no external drive found: plug one in and press r, or type a folder with /"))

    def action_usb_rescan(self):
        self.refresh_drives()
        if self.usb_root:
            self.open_usb(self.usb_root)

    def action_usb_default(self):
        """The drive under the cursor (drives list focused) or the open folder becomes the download + export folder."""
        drives_ = self.query_one("#drives", SelTable)
        target = self.usb_root
        if (self.focused is drives_ or not target) and 0 <= drives_.cursor_row < len(self.drive_rows):
            target = self.drive_rows[drives_.cursor_row]
        if not target:
            return
        cfg = settings()
        old_out, old_export = self.out, cfg.get("export") or self.out
        body = (f"downloads      {escape(short(old_out))} → [b]{escape(short(target))}[/]\n"
                f"rekordbox.xml  {escape(short(old_export))} → [b]{escape(short(target))}[/]")
        self.push_screen(ConfirmScreen("use as default folder", body), lambda yes: yes and self.apply_settings(
            cfg | {"format": self.fmt, "out": str(target), "export": str(target)},
            f"downloads and rekordbox.xml now go to {short(target)} (change it in settings, =)"))

    def action_focus_usbpath(self):
        self.query_one("#usbpath", Input).focus()

    @work(thread=True, exclusive=True, group="usbscan")
    def open_usb(self, root):
        """Worker: find the playlists on a drive/folder, then show 'all songs'."""
        self.usb_gen += 1
        self.call_from_thread(self.say, f"scanning {short(root)}…")
        try:
            lists, rekordbox = scan(root)
        except OSError as e:
            self.call_from_thread(self.say, f"can't read {short(root)}: {e}")
            return

        def show():
            self.usb_root, self.usb_lists = Path(root), lists
            box = self.query_one("#usblists", SelTable)
            box.clear()
            box.reset()
            for name, songs in lists:
                box.add_row(Text.assemble(name, (f"  {len(songs)}", DIM)))
            box.border_title = f"playlists · {short(root)}"
            self.head()
            self.say(f"{len(lists) - 1} playlists, {len(lists[0][1])} songs"
                     + (" · rekordbox export found: its own playlists (export.pdb) aren't read, its folders are" if rekordbox else "")
                     + " · ↑↓ in the playlists shows their songs")
            box.move_cursor(row=0)
            self.show_usb_list(0)
            box.focus()
        self.call_from_thread(show)

    @work(thread=True, exclusive=True, group="usbsongs")
    def show_usb_list(self, index):
        """Worker: read the tags of one playlist's songs (cached per file) and show them."""
        self.usb_gen += 1
        gen, songs = self.usb_gen, self.usb_lists[index][1]
        todo = [s for s in songs if str(s) not in self.usb_meta]
        for i, s in enumerate(todo, 1):
            if gen != self.usb_gen:  # another playlist was picked meanwhile
                return
            self.usb_meta[str(s)] = song_info(s)
            if i % 50 == 0:
                self.call_from_thread(self.say, f"reading tags {i}/{len(todo)}…")

        def show():
            if gen == self.usb_gen:
                self.usb_order = [self.usb_meta[str(s)] for s in songs]
                self.fill_usb_songs()
                self.query_one("#usbsongs", SelTable).border_title = f"songs · {self.usb_lists[index][0]} · {len(songs)}"
                self.head()
        self.call_from_thread(show)

    def fill_usb_songs(self, keep=(), cursor=None):
        """(Re)build the songs table in the current sort; keep/cursor = song dicts (by identity)."""
        table = self.query_one("#usbsongs", SelTable)
        s = self.sort["usbsongs"]
        pos = {id(t): i for i, t in enumerate(self.usb_order)}
        self.usb_songs = (sort_rows(self.usb_order, *s, lambda t: (t, None, {"n": pos[id(t)], "fmt": t["fmt"], "cues": int(t["cues"])}))
                          if s else list(self.usb_order))
        table.clear(columns=True)
        table.reset()
        title_w, artist_w = self.text_widths(70, panes=38)
        for label, key, w in (("#", "n", None), ("title", "title", title_w), ("artist", "artist", artist_w), ("folder", "pl", 16),
                              ("bpm", "bpm", None), ("key", "key", None), ("cam", "cam", None), ("time", "time", None),
                              ("fmt", "fmt", None), ("cues", "cues", None)):
            self.col(table, label, key, w)
        for i, t in enumerate(self.usb_songs):
            table.add_row(str(pos[id(t)] + 1), t["name"], ", ".join(t["artists"]), t.get("playlist", ""),
                          f"{t['bpm']:.0f}" if t["bpm"] else "-", t["key"] or "-", cam_cell(t),
                          mmss(t["duration"]) if t["duration"] else "-", t["fmt"], STATUS["ok"] if t["cues"] else "-", key=str(i))
        self.restore(table, [i for i, t in enumerate(self.usb_songs) if id(t) in keep],
                     next((i for i, t in enumerate(self.usb_songs) if t is cursor), None))

    # --- deck (dj info + cover) ---
    def on_data_table_row_highlighted(self, event):
        if event.data_table.id == "usblists" and 0 <= event.cursor_row < len(self.usb_lists):
            self.show_usb_list(event.cursor_row)
            return
        if event.data_table.id == "tracks" and self.tracks and event.row_key is not None:
            self.render_deck(self.tracks[event.cursor_row])
        elif event.data_table.id == "atable" and self.installed and event.row_key is not None:
            self.render_ainfo(event.cursor_row)

    def render_deck(self, t):
        """Deck panel: title, BPM/key/Camelot, DJ feature meters, cover."""
        info = self.query_one("#deckinfo", Static)
        if t is None:
            info.update(f"\n[{DIM}]no playlist loaded · pick one in the browser (enter) or paste a link (/)[/]")
            return
        f = t["features"]
        cam = f"[{t['camelot_color']}]{t['camelot']}[/]" if t["camelot_color"] else (t["camelot"] or "-")
        album = " · ".join(x for x in (escape(t["album"]), t["date"][:4]) if x)
        lines = [
            f"[b #ffffff]{escape(t['name'])}[/]  [#9e9e9e]{escape(', '.join(t['artists']))}[/]",
            f"[{DIM}]{album or '-'}{' · ✔ on disk' if id(t) in self.on_disk else ''}[/]",
            f"[{DIM}]BPM[/] [b]{round(t['bpm']) if t['bpm'] else '-'}[/]   [{DIM}]KEY[/] [b]{t['key'] or '-'}[/]   "
            f"[{DIM}]CAMELOT[/] [b]{cam}[/]{f' [{DIM}]est.[/]' if t.get('key_estimated') else ''}   [{DIM}]TIME[/] [b]{mmss(t['duration'])}[/]",
        ]
        if any(f.get(k) is not None for k, _ in FEATURES):
            for (k1, _), (k2, _) in zip(FEATURES[:3], FEATURES[3:]):
                lines.append(f"{meter(k1, f.get(k1))}     {meter(k2, f.get(k2))}")
        else:  # a block of empty meters said nothing; one line says why
            lines.append(f"[{DIM}]no energy/danceability data for this track (ReccoBeats doesn't know it)[/]")
        info.update("\n".join(lines))
        if not GRAPHICS:
            return
        if t["cover"] in self.covers:
            self.query_one("#cover", CoverImage).image = self.covers[t["cover"]]
        elif t["cover"]:
            self.fetch_cover(t["cover"])

    @work(thread=True, exclusive=True, group="cover")
    def fetch_cover(self, url):
        """Worker: download a cover once (kept in memory) and show it if that track is still selected."""
        try:
            img = PILImage.open(io.BytesIO(requests.get(url, timeout=15).content))
            img.load()
        except Exception:
            return
        self.covers[url] = img

        def apply():
            if (cur := self.current()) and cur["cover"] == url:
                self.query_one("#cover", CoverImage).image = img
        self.call_from_thread(apply)

    # --- analyzer tab: installed songs, analyse (grid + hot cues per section), export (rekordbox + DJUCED xml) ---
    def refresh_analyzer(self):
        """Re-scan the output folder and rebuild the Analyzer table."""
        if self.exporting:  # rows are being updated by the running analysis
            return
        table = self.query_one("#atable", SelTable)
        self.ainstalled = installed(self.out)  # folder order; self.installed is the sorted view
        self.fill_analyzer()
        table.border_title = f"installed songs in {short(self.out)} · x exports to {short(xml_path(self.out))}"
        todo = sum(1 for *_, a in self.installed if (a or {}).get("version") != VERSION)  # new, or from an older djacked
        self.say((f"{todo} not analysed yet · A analyses them (selected, or all)" if todo else "everything is analysed · x exports · A re-analyses")
                 if self.installed else "nothing downloaded yet · download in the 1 Downloader tab")
        self.render_ainfo(table.cursor_row if self.installed else None)

    def fill_analyzer(self, keep=(), cursor=None):
        """(Re)build the Analyzer rows in the current sort; keep/cursor = file keys to keep selected / land on."""
        table = self.query_one("#atable", SelTable)
        s = self.sort["atable"]
        pos = {row[0]: i for i, row in enumerate(self.ainstalled)}
        self.installed = (sort_rows(self.ainstalled, *s, lambda row: (*row[1:], {"#": pos[row[0]], "fmt": Path(row[0]).suffix}))
                          if s else list(self.ainstalled))
        table.clear(columns=True)  # rebuilt on every visit (reset() only clears the selection)
        table.reset()
        title_w, artist_w = self.text_widths(95)
        # same DJ columns as the Downloader's collection (features only for files downloaded with their Spotify data)
        for label, key, w in (("#", "#", None), ("title", "title", title_w), ("artist", "artist", artist_w),
                              ("playlist", "playlist", 16), ("bpm", "bpm", None), ("key", "key", None), ("cam", "cam", None),
                              ("time", "time", None), *((short, short, None) for _, short in FEATURES),
                              ("fmt", "fmt", None), ("hot cues", "cues", 10)):
            self.col(table, label, key, w)
        for i, (key, t, a) in enumerate(self.installed):
            bpm = (a or {}).get("bpm") or t["bpm"]
            table.add_row(str(pos[key] + 1), t["name"], ", ".join(t["artists"]), t.get("playlist", ""),
                          f"{bpm:.0f}" if bpm else "-", best_key(t, a) or "-", cam_cell(t, a),
                          mmss(t["duration"]) if t["duration"] else "-", *(feat_cell(t, a, k) for k, _ in FEATURES),
                          Path(key).suffix[1:], cue_tags(a), key=str(i))
        self.restore(table, [i for i, row in enumerate(self.installed) if row[0] in keep],
                     next((i for i, row in enumerate(self.installed) if row[0] == cursor), None))

    def render_ainfo(self, row):
        """Analyzer panel for one row: grid and hot cues."""
        info = self.query_one("#ainfo", Static)
        if row is None or not 0 <= row < len(self.installed):
            info.update(f"\n[{DIM}]no downloads yet in {escape(str(Path(self.out).resolve()))}: use the downloader tab (1)[/]")
            return
        key, t, a = self.installed[row]
        if a:
            grid = (f"[b]{a['bpm']:.1f}[/] BPM · " + ("constant grid" if len(a["tempo"]) == 1 else f"{len(a['tempo'])} tempo markers")
                    if a["bpm"] else "no beat found")
        else:
            grid = f"[{DIM}]not analysed · A analyse[/]"
        legend = "  ".join(f"[b {SECTION_COLORS[lab]}]{tag}[/] [{DIM}]{lab.lower()}[/]" for lab, tag in SECTION_TAGS.items())
        info.update(f"[b #ffffff]{escape(t['name'])}[/]  [#9e9e9e]{escape(', '.join(t['artists']))}[/]  [{DIM}]{escape(key)}[/]\n"
                    f"[{DIM}]GRID[/] {grid}   [{DIM}]KEY[/] [b]{best_key(t, a) or '-'}[/]\n\n"
                    f"[{DIM}]CUES[/] " + (cues_text(a) if a else f"[{DIM}]-[/]") + "\n"
                    f"[{DIM}]hot cue letters:[/] {legend}")

    def action_analyse(self, xml=False):
        """A: analyse what's missing; if nothing is missing, re-analyse them all. x (xml=True) never re-analyses."""
        if self.installed and not self.exporting:
            selected = sorted(self.query_one("#atable", SelTable).selected)
            rows = selected or list(range(len(self.installed)))
            scope = f"{len(rows)} selected" if selected else f"all {len(rows)} songs"
            force = not xml and all((self.installed[r][2] or {}).get("version") == VERSION for r in rows)
            self.exporting = True
            self.busy(True)
            self.head()
            self.analyse_rows(rows, xml, force, scope)

    def action_export(self):
        self.action_analyse(xml=True)

    @work(thread=True)
    def analyse_rows(self, rows, xml, force=False, scope=""):
        """Worker: analyse the given Analyzer rows, update their cells, optionally write rekordbox.xml."""
        bar, table = self.query_one("#bar", ProgressBar), self.query_one("#atable", SelTable)

        def progress(done, total, label, err):
            self.call_from_thread(bar.update, total=total, progress=done)
            self.call_from_thread(self.say, f"analysing {done}/{total} ({scope}) · {'✘ ' + err if err else '✔'} {label}")
        self.call_from_thread(self.say, f"{'exporting' if xml else 'analysing'} {scope}: beat grids & cues…")
        try:
            entries = [self.installed[r][:2] for r in rows]
            lib, failed = analyse_files(entries, self.out, progress, force)
            for r in rows:
                key, t, _ = self.installed[r]
                self.installed[r] = (key, t, (lib.get(key) or {}).get("analysis"))
                self.ainstalled = [self.installed[r] if row[0] == key else row for row in self.ainstalled]  # keep both views in step
                self.call_from_thread(table.update_cell, str(r), "cues", cue_tags(self.installed[r][2]))
                if bpm := (self.installed[r][2] or {}).get("bpm"):
                    self.call_from_thread(table.update_cell, str(r), "bpm", f"{bpm:.0f}")
                self.call_from_thread(table.update_cell, str(r), "key", best_key(t, self.installed[r][2]) or "-")
                self.call_from_thread(table.update_cell, str(r), "cam", cam_cell(t, self.installed[r][2]))
                for name, col in FEATURES:
                    self.call_from_thread(table.update_cell, str(r), col, feat_cell(t, self.installed[r][2], name))
            msg = f"analysed {len(entries) - len(failed)}/{len(entries)} ({scope})"
            if xml:
                path = xml_path(self.out)
                path.parent.mkdir(parents=True, exist_ok=True)
                write_rekordbox(lib, Path(self.out), path)
                msg = f"exported {scope} ({len(lib)} tracks in the file) → {short(path)} (import it in rekordbox / DJUCED)"
            self.call_from_thread(self.say, msg + (f" · {len(failed)} failed (see --log)" if failed else ""))
            self.call_from_thread(self.render_ainfo, table.cursor_row)
        except Exception as e:
            log.exception("analyse/export failed")
            self.call_from_thread(self.say, f"analyse error: {e}")
        self.exporting = False
        self.call_from_thread(self.busy, False)
        self.call_from_thread(self.head)

    def action_dedupe(self):
        """X: songs on disk in several formats → ask which format to keep, delete the others."""
        if self.exporting:
            self.say("removing duplicates waits until the running job is finished")
            return
        groups = duplicates([key for key, *_ in self.ainstalled])
        if not groups:
            self.say("no duplicates: every song is on disk in one format only")
            return

        keys = [key for key, *_ in self.ainstalled]

        def delete(fmt):
            gone = remove_duplicates(self.out, keys, fmt)
            self.refresh_analyzer()
            self.say(f"kept .{fmt} · deleted {len(gone)} duplicate files")

        def picked(fmt):
            if fmt:
                n = sum(len(ks) - 1 for ks in groups.values() if any(k.endswith("." + fmt) for k in ks))
                self.push_screen(ConfirmScreen("delete files", f"[b #ff5f5f]Delete {plural(n, 'file')} from disk?[/]\n"
                                               f"Every song that has a .{fmt} file keeps only that one. This can't be undone."),
                                 lambda yes: delete(fmt) if yes else self.say("nothing deleted"))
        self.push_screen(DupesScreen(groups), picked)

    def action_repick(self):
        """Wrong upload? Show every candidate for the track under the cursor and replace the file with the pick."""
        table = self.query_one("#atable", SelTable)
        if self.installed and not self.exporting and table.row_count:
            self.exporting = True  # one job at a time in the Analyzer
            self.repick_row(table.cursor_row)

    @work(thread=True)
    def repick_row(self, row):
        """Worker: search again, let the user choose, swap the file."""
        key, t, _ = self.installed[row]
        self.call_from_thread(self.say, f"searching uploads for {track_label(t)}…")
        try:
            ok = repick(self.out, Path(self.out) / key, t, lambda cands: self.ask_source(t, cands, Control()))
            self.call_from_thread(self.say, f"replaced {track_label(t)} · A analyses it again" if ok else "kept the old file")
        except Exception as e:
            log.exception("re-pick failed: %s", key)
            self.call_from_thread(self.say, f"re-pick failed: {e}")
        self.exporting = False
        self.call_from_thread(self.refresh_analyzer)

    def ask_source(self, t, cands, ctl):
        """Called from a download worker: show the chooser and wait for the answer (or a stop)."""
        answer, done = {}, threading.Event()

        def finish(pick):
            answer["pick"] = pick
            done.set()
        screen = ChooseScreen(t, cands)
        self.call_from_thread(self.push_screen, screen, finish)
        try:
            while not done.wait(0.2):
                ctl.checkpoint()  # raises Stopped when D was pressed
        except Stopped:
            self.call_from_thread(screen.close)  # don't leave it on screen
            raise
        return answer["pick"]

    # --- download / pause / stop ---
    def action_download(self):
        if self.ctl:
            self.ctl.toggle_pause()
            self.say("paused · d resume · D stop" if self.ctl.paused else "resumed")
            self.head()
        elif self.tracks and not self.loading:
            selected = sorted(self.query_one("#tracks", SelTable).selected)
            if selected:
                self.say(f"downloading the {len(selected)} selected tracks…")
                self.start_download(selected)
                return
            new = sum(1 for t in self.tracks if id(t) not in self.on_disk)
            if not new:
                self.say("every track of this playlist is already on disk")
                return
            # nothing selected = the whole playlist: one keypress could start hundreds of downloads, so ask
            body = (f"Download [b]{new}[/] new tracks of [b]{escape(self.title_)}[/] as {FORMATS[self.fmt][0]}?\n"
                    f"[{DIM}]{len(self.tracks) - new} already on disk are skipped · to pick tracks instead: "
                    f"esc, then space to select[/]")
            self.push_screen(ConfirmScreen("download playlist", body),
                             lambda yes: (self.say(f"downloading the whole playlist ({new} new tracks)…"),
                                          self.start_download(list(range(len(self.tracks))))) if yes else None)

    def start_download(self, rows):
        self.ctl = Control()
        self.busy(True)
        self.head()
        self.grab(rows, self.fmt, self.ctl)

    def action_stop(self):
        if self.ctl:
            self.ctl.stop()
            self.say("stopping…")

    @work(thread=True)
    def grab(self, rows, fmt, ctl):
        """Worker: download the given collection rows and keep their status cells up to date."""
        table, bar = self.query_one("#tracks", SelTable), self.query_one("#bar", ProgressBar)
        todo = [self.tracks[r] for r in rows]
        self.call_from_thread(bar.update, total=len(todo), progress=0)
        failed, done, active = 0, 0, set()
        try:
            choose = lambda t, cands: self.ask_source(t, cands, ctl)  # noqa: E731
            for pos, label, status in download(todo, Path(self.out), fmt, ctl, jobs=self.jobs, choose=choose):
                key = str(rows[pos - 1])
                if status == "start" or status.endswith("%"):
                    active.add(key)
                    cell = Text(status.rjust(4), "yellow") if status.endswith("%") else STATUS["start"]
                    self.call_from_thread(table.update_cell, key, "st", cell)
                    if status == "start":
                        self.call_from_thread(self.say, f"{done}/{len(todo)} · {len(active)} downloading · ▸ {label}")
                    continue
                active.discard(key)
                mark = STATUS.get(status, Text("✘", "red"))
                self.call_from_thread(table.update_cell, key, "st", mark)
                done += 1
                failed += status.startswith("FAILED")
                self.call_from_thread(bar.advance, 1)
                self.call_from_thread(self.say, f"{done}/{len(todo)} · {len(active)} downloading · {mark.plain} {label}"
                                      + (f" · {status[8:]}" if status.startswith("FAILED") else ""))
            msg = (f"done · {done - failed}/{len(todo)} ok" + (f" · {failed} failed (✘ rows; see --log)" if failed else "")
                   + f" · {FORMATS[fmt][0]} → {short(self.out)} · 2 Analyzer to analyse them")
        except Stopped:
            for key in active:
                self.call_from_thread(table.update_cell, key, "st", STATUS["stop"])
            msg = f"stopped · {done}/{len(todo)} done · unfinished tracks kept as .part (resume next time)"
        except Exception as e:
            log.exception("download run failed")
            msg = f"error: {e}"
        self.ctl = None
        for r in rows:  # ✔ for what is now on disk (deck + header count)
            if track_file(self.out, self.tracks[r]):
                self.on_disk.add(id(self.tracks[r]))
        self.call_from_thread(self.busy, False)
        self.call_from_thread(self.say, msg)
        self.call_from_thread(self.head)

    # --- clipboard ---
    def copy(self, text):
        """Copy text to every clipboard we can reach."""
        self.copy_to_clipboard(text)  # OSC 52 (works over ssh) + Textual's own clipboard
        clip_set(text)
        self.say(f"copied {len(text.splitlines())} line(s)")

    def action_ctrl_c(self):
        """Ctrl+C: copy if text is selected in an input; otherwise ask, and a second Ctrl+C quits."""
        if isinstance(self.screen, QuitScreen):
            self.action_quit()
            return
        w = self.focused
        if isinstance(w, Input) and w.selected_text and not w.password:
            self.copy(w.selected_text)
            return
        self.push_screen(QuitScreen(bool(self.ctl or self.exporting)), lambda quit_: self.action_quit() if quit_ else None)

    def on_paste(self, event):  # inputs handle (and stop) their own pastes
        self.paste(event.text)

    @work(thread=True, exclusive=True, group="paste")
    def action_paste(self):  # the clipboard tool can take a second (PowerShell on Windows): not on the UI thread
        text = clip_get()
        self.call_from_thread(self.paste, self.clipboard if text is None else text)

    def paste(self, text):
        """Into the focused input; else a Spotify link loads (Downloader) or a folder opens (USB Manager)."""
        text = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
        if not text:
            return
        w = self.focused
        if isinstance(w, Input):
            if w.selected_text:
                w.delete_selection()
            w.insert_text_at_cursor(text)
            return
        tab = self.query_one("#tabs", TabbedContent).active
        if tab == "downloader" and SPOTIFY_LINK.search(text):
            self.query_one("#source", Input).value = text
            self.load_sources([text])
        elif tab == "usb" and Path(text.strip('"')).expanduser().is_dir():
            self.open_usb(Path(text.strip('"')).expanduser().resolve())
        else:
            self.say("paste a Spotify playlist link in the Downloader, or a folder in the USB Manager")

    def action_ask_quit(self):
        """q: quit at once when idle; ask first while a download or analysis would be cut off."""
        if self.ctl or self.exporting:
            self.push_screen(QuitScreen(True), lambda quit_: self.action_quit() if quit_ else None)
        else:
            self.action_quit()

    def action_quit(self):
        if self.ctl:
            self.ctl.stop()  # let yt-dlp abort cleanly; .part files resume next time
        self.exit()


def run_tui(source, out, fmt, login, jobs=3):
    """Start the TUI. `login` is a SpotAPI login or None (guest: public playlists only)."""
    # analysis worker processes: start their helpers now, they pass sys.stderr's fd and Textual replaces sys.stderr
    if sys.platform != "win32":  # Windows has no forkserver (analysis uses spawn there)
        import multiprocessing.forkserver
        multiprocessing.forkserver.ensure_running()
    DjackedApp(source, out, fmt, login, jobs).run()
