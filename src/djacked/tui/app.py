"""The Textual app: layout, key bindings, tab switching and the event routing shared by the three tabs."""
import logging
import re
import sys
import threading
from pathlib import Path

from rich.markup import escape
from rich.text import Text
from textual import work
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Input, ProgressBar, Static, TabbedContent, TabPane, Tree

from ..config import FEATURES
from ..logs import log
from ..profile import PROFILE, import_profile
from ..util import Stopped, save_settings, settings, short
from .analyzer import AnalyzerTab
from .clipboard import clip_get, clip_set
from .downloader import DownloaderTab
from .screens import ChooseScreen, FilterScreen, FormatMenu, HelpScreen, LoginScreen, NameScreen, QuitScreen, SettingsScreen
from .sorting import camelot_match, parse_filter, sort_value
from .theme import DIM, themed_css
from .usb_tab import UsbTab
from .widgets import GRAPHICS, CoverImage, SelTable


SPOTIFY_LINK = re.compile(r"open\.spotify\.com/.*playlist/|spotify:playlist:|^liked$", re.I)


class DjackedApp(DownloaderTab, AnalyzerTab, UsbTab, App):
    """Main window: Downloader, Analyzer and USB Manager tabs over a shared status bar.
    Each tab's methods live in its mixin (downloader.py, analyzer.py, usb_tab.py); bindings, layout, the
    event routing shared by the tabs, sorting/selection, clipboard and quit stay here. Styles: css/*.tcss."""
    TITLE = "djacked"
    ENABLE_COMMAND_PALETTE = False
    CSS = themed_css()  # css/app.tcss + css/screens.tcss in the theme's colours (setting "theme")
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
        Binding("p", "usb_playlist", "new playlist"),
        Binding("C", "usb_copy", "copy to drive"),
        Binding("m", "usb_add_m3u", "add to playlist", show=False),
        Binding("A", "analyse", "analyse"),
        Binding("x", "export", "export"),
        Binding("s", "sort(1)", "sort"),
        Binding("f", "cycle_format(1)", "format"),
        # vim keys (settings): h/l/j move in the tables, so the footer shows ? and L instead (std = standard only)
        Binding("l", "login('std')", "login"),
        Binding("L", "login('vim')", "login"),
        Binding("h", "help('std')", "help"),
        Binding("question_mark", "help('vim')", "help"),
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
        Binding("j", "jobs(1, 'std')", "parallel", show=False),
        Binding("J", "jobs(-1, 'std')", "fewer parallel", show=False),
        Binding("equals_sign", "settings", "settings", show=False),
        Binding("ctrl+f", "filter", "filter", show=False),
        Binding("question_mark", "help", "help", show=False),
        Binding("L", "login", "login", show=False),
        Binding("plus", "jobs(1)", "parallel", show=False),
        Binding("minus", "jobs(-1)", "fewer parallel", show=False),
        Binding("ctrl+c", "ctrl_c", "quit", priority=True, show=False),
        Binding("ctrl+v", "paste", "paste", priority=True, show=False),
    ]

    DOWNLOADER = {"download", "stop", "cycle_format", "jobs", "login", "focus_source", "select_new"}
    ANALYZER = {"analyse", "export", "repick", "dedupe", "select_unanalysed"}
    USB = {"focus_usbpath", "usb_rescan", "usb_default", "usb_playlist", "usb_copy", "usb_add_m3u"}

    def check_action(self, action, parameters):
        """Each tab only shows (and runs) its own keys; stop only while downloading, login only as a guest."""
        if action == "stop" and not self.ctl:
            return False
        if action == "login" and self.login:
            return False
        mode = parameters[-1] if parameters and parameters[-1] in ("std", "vim") else None
        if mode and (mode == "vim") != self.vim or action == "tab" and self.vim:  # vim: digits are counts, gt/gT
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
            # focus into the shown tab: else Textual hands the hidden table's focus to its neighbour
            # (the Analyzer's playlist list), and focusing that switches back to its tab
            self.query_one("#tracks", SelTable).focus()
            self.say(self.idle_message())
        self.head()

    def __init__(self, source, out, fmt, login, jobs):
        super().__init__()
        self.stopping = threading.Event()  # set on quit: running analysis stops between tracks
        self.source, self.out = source, out  # playlist given on the command line (or None), output folder
        self.login, self.fmt, self.jobs = login, fmt, jobs
        self.tracks, self.title_, self.library = [], "", []
        self.on_disk = set()  # id() of collection tracks whose file exists
        self.estimates = {}  # id() of downloaded tracks without ReccoBeats data -> their analysis (local feature estimates)
        self.loading, self.ctl, self.exporting = False, None, False
        self.lib = {}  # djacked-library.json: analysis (grid + cues) per downloaded file
        self.fetch_gen = 0  # bumped per playlist load; a slower, older load must not overwrite a newer one
        self.installed = []  # analyzer rows as shown (sorted): (file key, track, analysis)
        self.ainstalled = []  # the same rows in folder order
        self.afilter, self.afolders = None, [None]  # Analyzer side list: playlist folder shown (None = all)
        self.covers = {}  # url -> PIL image
        self.multi = False  # several playlists loaded (adds a playlist column)
        self.order = []  # collection in playlist order (self.tracks is the sorted view the table shows)
        self.sort = {"tracks": None, "atable": None, "usbsongs": None}  # table id -> (column key, descending) or None
        self.filters = {"tracks": None, "atable": None, "usbsongs": None}  # table id -> parse_filter() spec or None
        self.filter_text = {"tracks": "", "atable": "", "usbsongs": ""}  # what was typed, shown in the head
        self.vim = settings().get("keys") == "vim"  # vim keys in the tables (SelTable.on_key)
        # USB Manager: drives shown, open drive/folder, its playlists, songs of the open playlist (sorted view + order)
        self.drive_rows, self.usb_root, self.usb_lists, self.usb_songs, self.usb_order = [], None, [], [], []
        self.usb_nlists = 0  # real playlists on the drive (usb_lists also holds folder-tree nodes)
        self.usb_meta, self.usb_an, self.usb_gen = {}, {}, 0  # song_info per path (tags are slow on USB sticks); stale-worker guard
        self.usb_shown = 0  # index in usb_lists of the playlist whose songs are shown
        self.copying = False  # a copy to a drive is running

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
                with Horizontal(id="amain"):
                    yield SelTable(id="aplaylists", show_header=False)
                    yield SelTable(id="atable")
            with TabPane("3 USB Manager", id="usb"):
                with Horizontal(id="usbbar"):
                    yield Input(placeholder="› drive or folder path   (enter = open)", id="usbpath")
                with Horizontal(id="usbmain"):
                    with Vertical(id="usbleft"):
                        yield SelTable(id="drives", show_header=False)
                        yield Tree("playlists", id="usblists")
                    yield SelTable(id="usbsongs")
        with Horizontal(id="bottom"):
            yield ProgressBar(id="progress", show_eta=False)
            yield Static(id="status")
        yield Footer()

    def on_mount(self):
        self.query_one("#playlists", SelTable).add_column("playlist", key="name")
        self.query_one("#drives", SelTable).add_column("drive", key="name")
        self.query_one("#aplaylists", SelTable).add_column("playlist", key="name")
        self.query_one("#aplaylists").border_title = "playlists"
        self.query_one("#usblists", Tree).show_root = False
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
        Computed when a table is filled; a resize refills the tables (on_resize → refit)."""
        self.fitted_width = self.size.width  # refit() only refills when the window width really changed
        free = max(40, self.size.width - panes - fixed)
        return min(60, max(24, free * 6 // 10)), min(40, max(16, free * 4 // 10))

    def col(self, table, label, key, width=None):
        """Add a column; the sorted one gets ▲/▼."""
        s = self.sort[table.id]
        if s and s[0] == key:
            label = f"{label} {'▼' if s[1] else '▲'}"
        table.add_column(label, key=key, width=width)

    # --- small helpers ---
    def say(self, text):
        """Status line (also logged with --log)."""
        log.info(text)
        self.query_one("#status", Static).update(Text(text))

    def notify(self, message, *args, **kw):
        """Textual toast, also logged with --log."""
        log.log(logging.WARNING if kw.get("severity") in ("warning", "error") else logging.INFO, "notify: %s", message)
        return super().notify(message, *args, **kw)

    def busy(self, on):
        """Progress bar only while a download/analysis runs."""
        self.query_one("#progress", ProgressBar).set_class(on, "busy")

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
            info = (f" · usb · {short(self.usb_root)} · {self.usb_nlists} playlists · {len(self.usb_lists[0][1])} songs"
                    if self.usb_root and self.usb_lists else " · usb · pick a drive or type a folder (/)") + (f" · {sel}" if sel else "")
        elif tab == "analyzer":
            done = sum(1 for *_, a in self.installed if a)
            sel = self.query_one("#atable", SelTable).selection_info()
            info = (f" · analyzer{'' if self.afilter is None else ' · ' + (self.afilter or '(top folder)')} · {len(self.installed)} installed"
                    f" · {done} analysed") + (f" · {sel}" if sel else "")
        else:
            info = ""
            if self.tracks:
                info = f" · {self.title_} · {len(self.tracks)} tracks · {len(self.on_disk)} on disk"
            sel = self.query_one("#tracks", SelTable).selection_info()
            info += f" · {sel}" if sel else ""
        ftid = {"usb": "usbsongs", "analyzer": "atable"}.get(tab, "tracks")
        if self.filters[ftid]:
            shown = {"tracks": self.tracks, "atable": self.installed, "usbsongs": self.usb_songs}[ftid]
            total = {"tracks": self.order, "usbsongs": self.usb_order}.get(ftid)
            if total is None:  # Analyzer: the playlist side list narrows first
                total = [r for r in self.ainstalled if self.afilter is None or r[0].rpartition("/")[0] == self.afilter]
            info += f" · [#f0c674]filter “{escape(self.filter_text[ftid])}” {len(shown)}/{len(total)}[/]"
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

    # --- account / browser ---
    def action_login(self, mode=None):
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
        theme_changed = cfg.get("theme", "djacked") != (settings().get("theme") or "djacked")
        save_settings(cfg)
        self.fmt = cfg["format"]
        self.vim = cfg.get("keys") == "vim"
        self.refresh_bindings()  # footer: h / l or ? / L
        self.render_format()
        if theme_changed:
            saved += " · the new theme shows after a restart"
        if cfg["out"] != self.out:
            if self.ctl or self.exporting:
                self.notify("saved; the new download folder applies after the running job (restart)", severity="warning")
                return
            self.out = cfg["out"]
            if self.tracks:
                self.show(self.title_, self.order, self.multi)  # ✔ marks (order: the full list, tracks may be filtered) for the new folder
            if self.query_one("#tabs", TabbedContent).active == "analyzer":
                self.refresh_analyzer()
            if self.query_one("#tabs", TabbedContent).active == "usb":
                self.refresh_drives()
        self.say(saved)

    def action_import_profile(self):
        """Settings › import: merge a DJACKED profile (analyses + settings) from another computer."""
        if self.ctl or self.exporting:
            self.say("wait for the running download / analysis to finish, then import the profile")
            return
        body = (f"Path of the [b]{PROFILE}[/] exported on the other computer. Its analyses are added for the songs "
                f"that are in {escape(short(self.out))} too (same playlist folders), and its settings are taken "
                f"(your folders stay). Your Spotify login isn't in it.")
        self.push_screen(NameScreen("import profile", body, placeholder="e.g. /mnt/usb/" + PROFILE, verb="import"),
                         lambda path: path and self.run_import(path.strip().strip("'\"")))

    @work(thread=True)
    def run_import(self, path):
        try:
            n = import_profile(path, self.out)
        except (OSError, ValueError) as e:
            self.call_from_thread(self.notify, f"profile not imported: {e}", severity="error")
            return
        msg = (f"profile imported: {n['taken']} analys{'is' if n['taken'] == 1 else 'es'} taken, {n['kept']} already up to date"
               + (f" · {n['missing']} songs not in {short(self.out)}" if n["missing"] else "")
               + (f" · {n['different']} skipped (other file, different length)" if n["different"] else ""))
        self.call_from_thread(self.apply_settings, settings() | {"out": self.out}, msg)
        if self.query_one("#tabs", TabbedContent).active == "analyzer":
            self.call_from_thread(self.refresh_analyzer)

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

    def on_click(self, event):
        if event.widget is not None and event.widget.id == "fmt":
            r = event.widget.region

            def picked(name):
                if name:
                    self.fmt = name
                    self.render_format(announce=True)
            self.push_screen(FormatMenu(self.fmt, r.right, r.bottom), picked)

    # --- load playlists + features ---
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

    def action_select_harmonic(self):
        """c: tracks that mix harmonically with the one under the cursor (Camelot: same number, or ±1 same letter)."""
        tid = self.sort_tid()
        rows = {"tracks": [(t, None) for t in self.tracks], "usbsongs": [(t, self.usb_an.get(t["path"])) for t in self.usb_songs]}.get(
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

    def action_help(self, mode=None):
        self.push_screen(HelpScreen())

    def apply_sort(self, tid, sort):
        """Re-sort one table, keeping its selection and the row under the cursor."""
        if {"tracks": self.ctl, "atable": self.exporting}.get(tid):  # running jobs address rows by position
            self.say("sorting waits until the running job is finished")
            return
        if not {"tracks": self.tracks, "atable": self.installed, "usbsongs": self.usb_songs}[tid]:
            return
        self.sort[tid] = sort
        self.rebuild(tid)
        names = {"key": "key (Camelot)", "cam": "key (Camelot)", "st": "on disk", "pl": "playlist", "n": "#",
                 **{short: name for name, short in FEATURES}}
        self.say(f"sorted by {names.get(sort[0], sort[0])} {'▼' if sort[1] else '▲'} · s/S next/previous column · [ ▲ ] ▼ · ctrl+s # order"
                 if sort else "in # order")

    def rebuild(self, tid):
        """Refill one table in its current sort and filter, keeping the selection and the row under the cursor."""
        table = self.query_one(f"#{tid}", SelTable)
        rows = {"tracks": self.tracks, "atable": self.installed, "usbsongs": self.usb_songs}[tid]
        cursor = rows[table.cursor_row] if 0 <= table.cursor_row < len(rows) else None
        picked = [rows[r] for r in table.selected if r < len(rows)]
        if tid == "tracks":
            self.fill_tracks({id(t) for t in picked}, cursor)
        elif tid == "usbsongs":
            self.fill_usb_songs({id(t) for t in picked}, cursor)
        else:
            self.fill_analyzer({r[0] for r in picked}, cursor and cursor[0])

    # --- filter (ctrl+f, / in vim mode) ---
    def action_filter(self):
        tid = self.sort_tid()
        if {"tracks": self.ctl, "atable": self.exporting}.get(tid):  # running jobs address rows by position
            self.say("filtering waits until the running job is finished")
            return
        where = {"tracks": "tracks", "atable": "installed songs", "usbsongs": "songs"}[tid]
        self.push_screen(FilterScreen(self.filter_text[tid], where), lambda text: self.set_filter(tid, text))

    def set_filter(self, tid, text):
        """FilterScreen result: '' clears, None (esc) changes nothing."""
        if text is None:
            return
        spec = parse_filter(text)
        self.filters[tid], self.filter_text[tid] = spec, text if spec else ""
        self.rebuild(tid)
        if tid == "atable":
            self.render_ainfo(0 if self.installed else None)
        self.head()
        shown = len({"tracks": self.tracks, "atable": self.installed, "usbsongs": self.usb_songs}[tid])
        self.say(f"filter: {shown} shown · actions apply to what is shown · ctrl+f again to change, empty clears"
                 if spec else "filter cleared: everything shown")

    # --- refit the tables to a new window size (column widths are computed when a table is filled) ---
    def on_resize(self, event):
        if getattr(self, "refit_timer", None):
            self.refit_timer.stop()
        self.refit_timer = self.set_timer(0.4, self.refit)  # once the drag of the window edge settles

    def refit(self):
        if self.size.width == getattr(self, "fitted_width", None):  # e.g. the resize Textual sends at start
            return
        busy = {"tracks": self.ctl, "atable": self.exporting}
        for tid in ("tracks", "atable", "usbsongs"):
            rows = {"tracks": self.tracks, "atable": self.installed, "usbsongs": self.usb_songs}[tid]
            if rows and not busy.get(tid):
                self.rebuild(tid)

    # --- USB Manager: drives / any folder → playlists (folders, M3U) → songs ---
    # --- deck (dj info + cover) ---
    def on_tree_node_highlighted(self, event):
        if event.control.id == "usblists" and event.node.data is not None:
            self.show_usb_list(event.node.data)

    def on_data_table_row_highlighted(self, event):
        if event.data_table.id == "aplaylists":
            self.pick_afilter(event.cursor_row)
            return
        if event.data_table.id == "tracks" and self.tracks and event.row_key is not None:
            self.render_deck(self.tracks[event.cursor_row])
        elif event.data_table.id == "atable" and self.installed and event.row_key is not None:
            self.render_ainfo(event.cursor_row)

    # --- analyzer tab: installed songs, analyse (grid + hot cues per section), export (rekordbox + DJUCED xml) ---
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
        self.push_screen(QuitScreen(bool(self.ctl or self.exporting or self.copying)), lambda quit_: self.action_quit() if quit_ else None)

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
        if self.ctl or self.exporting or self.copying:
            self.push_screen(QuitScreen(True), lambda quit_: self.action_quit() if quit_ else None)
        else:
            self.action_quit()

    def call_from_thread(self, callback, *args, **kwargs):
        """Like App.call_from_thread, but a no-op once quitting: a worker still running (an analysis finishing its
        track) would otherwise wait forever on the closed event loop and keep the process from exiting."""
        if self.stopping.is_set():
            return None
        return super().call_from_thread(callback, *args, **kwargs)

    def action_quit(self):
        self.stopping.set()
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
