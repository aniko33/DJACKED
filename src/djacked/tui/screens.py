"""Pop-up screens: Spotify login, confirmations (quit, big downloads), download chooser, format menu, settings."""
import threading
from pathlib import Path
import webbrowser

from rich.markup import escape
from rich.text import Text
from textual import work
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Select, SelectionList, Static
from textual.widgets.option_list import Option

from ..config import FORMATS, SETTINGS
from ..login_page import start_login_server
from ..logs import log
from ..spotify import logout, save_login
from ..util import settings, windows_root
from ..tracks import track_label
from ..util import mmss
from .theme import ACCENT, DIM, THEME, THEMES


class LoginScreen(ModalScreen):
    """Login dialog: opens the local login page, or takes a pasted sp_dc cookie. Dismisses with the login or "logout"."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]

    def __init__(self):
        super().__init__()
        self.url, self.server = start_login_server(self.from_page)

    def compose(self):
        with Vertical(id="dialog"):
            yield Static(f"[b {ACCENT}]log in to spotify[/]   [{DIM}]esc to cancel[/]")
            yield Static(f"A login page opened in your browser: click [b]import my Spotify login[/] there.\n"
                         f"[{DIM}]{self.url}[/]")
            yield Static(f"[{DIM}]or paste the sp_dc cookie here (F12 → Application → Cookies → open.spotify.com):[/]")
            yield Input(placeholder="sp_dc cookie (ctrl+v)", password=True, id="cookie")
            with Horizontal(id="buttons"):
                yield Button("open login page", id="page")
                yield Button("log in with cookie", id="do_login")
                if self.app.login:
                    yield Button("log out", id="logout")
            yield Static("", id="msg")

    def on_mount(self):
        self.query_one("#dialog").border_title = "account"
        webbrowser.open(self.url)

    def on_unmount(self):
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    def from_page(self, login):
        """The login page succeeded (called from the web server thread)."""
        self.app.call_from_thread(self.dismiss, login)

    def on_button_pressed(self, event):
        if event.button.id == "page":
            webbrowser.open(self.url)
        elif event.button.id == "logout":
            logout()
            self.dismiss("logout")
        else:
            self.try_login()

    def on_input_submitted(self):
        self.try_login()

    def try_login(self):
        """Check the pasted cookie in the background."""
        cookie = self.query_one("#cookie", Input).value.strip()
        if cookie:
            self.query_one("#msg", Static).update(f"[{DIM}]checking with spotify…[/]")
            self.check(cookie)

    @work(thread=True, exclusive=True)
    def check(self, cookie):
        """Worker: validate the cookie with Spotify."""
        try:
            self.app.call_from_thread(self.dismiss, save_login(cookie))
        except Exception as e:
            log.exception("login failed")
            self.app.call_from_thread(self.query_one("#msg", Static).update, f"✘ {escape(str(e))}")

class ConfirmScreen(ModalScreen):
    """Yes/no question for a big action (e.g. download a whole playlist). Dismisses with True/False."""
    BINDINGS = [Binding("escape,n", "dismiss(False)", "no"), Binding("enter,y", "dismiss(True)", "yes")]

    def __init__(self, title, body):
        super().__init__()
        self.title_, self.body = title, body

    def compose(self):
        yield Static(f"{self.body}\n\n[b]enter[/]/[b]y[/] yes · [b]esc[/]/[b]n[/] no", id="confirmbox")

    def on_mount(self):
        self.query_one("#confirmbox").border_title = self.title_

    def on_click(self, event):
        if event.widget is self:
            self.dismiss(False)


class NameScreen(ModalScreen):
    """Ask for a name (e.g. a new playlist). Dismisses with the stripped text, or None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]

    def __init__(self, title, body, placeholder="", verb="create"):
        super().__init__()
        self.title_, self.body, self.placeholder, self.verb = title, body, placeholder, verb

    def compose(self):
        with Vertical(id="namebox"):
            yield Static(self.body)
            yield Input(placeholder=self.placeholder)
            yield Static(f"[{DIM}][b]enter[/] {self.verb} · [b]esc[/] cancel[/]")

    def on_mount(self):
        self.query_one("#namebox").border_title = self.title_
        self.query_one(Input).focus()

    def on_input_submitted(self, event):
        event.stop()
        if event.value.strip():
            self.dismiss(event.value.strip())


class FilterScreen(ModalScreen):
    """ctrl+f (or / in vim mode): one line of filter words for the active table. Dismisses with the text ('' =
    clear the filter) or None (esc). A malformed bpm:/key: term is explained under the input, not applied."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]

    def __init__(self, text, where):
        super().__init__()
        self.text, self.where = text, where

    def compose(self):
        from .sorting import FILTER_HELP
        with Vertical(id="filterbox"):
            yield Static(f"Show only the {self.where} that match [b]every[/] word:")
            yield Input(self.text, placeholder="e.g.  daft bpm:120-128 key:8A~ new", id="ftext")
            yield Static("", id="ferror")
            yield Static(f"[{DIM}]{escape(FILTER_HELP)}\n[b]enter[/] apply · empty + enter = show all · [b]esc[/] cancel[/]")

    def on_mount(self):
        self.query_one("#filterbox").border_title = "filter"
        self.query_one(Input).focus()

    def on_input_changed(self, event):
        self.query_one("#ferror", Static).update("")

    def on_input_submitted(self, event):
        from .sorting import parse_filter
        event.stop()
        try:
            parse_filter(event.value)
        except ValueError as e:
            self.query_one("#ferror", Static).update(f"[#ff5f5f]{escape(str(e))}[/]")
            return
        self.dismiss(event.value.strip())


class QuitScreen(ModalScreen):
    """Ctrl+C confirmation; warns when a download would be interrupted."""
    BINDINGS = [Binding("escape", "dismiss(False)", "stay"), Binding("n", "dismiss(False)", "stay"),
                Binding("q", "dismiss(True)", "quit")]

    def __init__(self, downloading):
        super().__init__()
        self.downloading = downloading

    def compose(self):
        warn = ("\n[#f0c674]A download or analysis is running: it will stop. Unfinished tracks resume next time.[/]\n"
                if self.downloading else "")
        yield Static(f"[b #ff5f5f]Quit djacked?[/]\n{warn}\n"
                     f"press [b]ctrl+c[/] or [b]q[/] to quit · [b]esc[/] to stay", id="quitbox")

    def on_mount(self):
        self.query_one("#quitbox").border_title = "quit"

    def on_click(self, event):
        if event.widget is self:
            self.dismiss(False)

class ChooseScreen(ModalScreen):
    """No sure match for a track: the user picks the right upload (or skips the track)."""
    BINDINGS = [Binding("escape", "dismiss(None)", "skip")]

    def __init__(self, t, cands):
        super().__init__()
        self.t, self.cands, self.stale = t, cands, False

    def close(self):
        """The download was stopped: go away now if on top, else as soon as the screen above closes."""
        self.stale = True
        if self.app.screen is self:
            self.dismiss(None)

    def on_screen_resume(self):
        if self.stale:
            self.dismiss(None)

    def compose(self):
        t = self.t
        head = Text.from_markup(f"[b #f0c674]Which one is it?[/] [b #ffffff]{escape(track_label(t))}[/]  "
                                f"[{DIM}]{mmss(t['duration'])} on spotify · no sure match · esc = skip[/]\n")
        opts = [Option(head, disabled=True)]
        for i, c in enumerate(self.cands):
            diff = round(c["duration"] - t["duration"])
            tone = "#5fd75f" if abs(diff) <= 30 else "#ff9f43"
            opts.append(Option(Text.from_markup(
                f"[b]{escape(c['title'])}[/]\n[#9e9e9e]{escape(c['by'])}[/]  [{DIM}]{c['source']}[/]  "
                f"{mmss(c['duration'])} [{tone}]({diff:+d}s)[/]\n"), id=str(i)))
        opts.append(Option(Text.from_markup(f"[{DIM}]✘ skip this track[/]"), id="skip"))
        yield OptionList(*opts, id="choose")

    def on_mount(self):
        box = self.query_one("#choose", OptionList)
        box.border_title = "choose the download"
        box.highlighted = 1
        box.focus()

    def on_option_list_option_selected(self, event):
        event.stop()
        self.dismiss(None if event.option.id == "skip" else self.cands[int(event.option.id)])

HELP = [  # (section, [(keys, what)]); keep in step with the BINDINGS in app.py and widgets.py
    ("general", [("1 · 2 · 3", "Downloader · Analyzer · USB tab"), ("h · ?", "this help"),
                 ("=", "settings: format, folders, theme, keys"), ("l · L", "log in to Spotify"), ("ctrl+v", "paste"),
                 ("ctrl+f", "filter: words bpm: key: new"), ("q · ctrl+c", "quit")]),
    ("select (every tab)", [("space", "select / unselect, cursor moves down"), ("shift+↑↓", "range (from a selected row: deselects)"),
                            ("mouse drag", "range, like shift+↑↓"), ("home/end · g/G", "first / last row"),
                            ("shift+pgup/pgdn", "range by a page"), ("shift+home/end", "range to the top / end"),
                            ("ctrl+click", "select / unselect"),
                            ("a", "select all / none"), ("i", "invert the selection"), ("esc", "clear the selection"),
                            ("n", "select what's left to do"),
                            ("c", "select tracks that mix with this one")]),
    ("sort (every tab)", [("s · S", "sort by the next · previous column"), ("[ · ]", "ascending ▲ · descending ▼"),
                          ("ctrl+s", "back to the original order (#)"), ("click a header", "sort by it, again to reverse")]),
    ("downloader", [("/", "type or paste a playlist link"), ("enter", "load the picked playlist(s)"),
                    ("d", "download selected · again = pause"), ("D", "stop the download"),
                    ("f · F", "next · previous format"), ("j · J  + · -", "more · fewer parallel downloads")]),
    ("usb manager", [("enter", "open the drive under the cursor"), ("/", "open any folder by path"),
                     ("C", "copy selected / shown songs to a drive"), ("m", "add them to an M3U playlist here"),
                     ("r", "look for drives again"), ("u", "use it as download + export folder"), ("↑↓ playlists", "show that playlist's songs"),
                     ("enter playlists", "fold / unfold a folder"), ("p", "new M3U from the selected songs")]),
    ("analyzer", [("↑↓ playlists", "show only that playlist's songs"), ("A", "analyse: grid, key, hot cues"),
                  ("x", "export: pick rekordbox.xml, collection.nml, .m3u8, Serato crates, DJACKED profile"), ("p", "re-pick this song's source"),
                  ("X", "remove duplicates: keep one format")]),
    ("vim keys (settings › keys)", [("j · k", "down · up (5j = 5 rows)"), ("gg · G", "first · last row (5G = row 5)"),
                                    ("ctrl+d · ctrl+u", "half a page down · up"), ("V", "visual range: j/k select, V/esc ends"),
                                    ("gt · gT", "next · previous tab"),
                                    ("/", "filter"), ("+ - ? L", "parallel · help · login")]),
]


VIM_KEYS = {"1 · 2 · 3": "gt · gT", "h · ?": "?", "l · L": "L", "j · J  + · -": "+ · -"}  # vim mode: h/l/j move


class HelpScreen(ModalScreen):
    """Every key, grouped (the footer only shows the main ones)."""
    BINDINGS = [Binding("escape,h,q,question_mark", "dismiss(None)", "close")]

    def compose(self):
        def column(sections):  # plain Text, not markup: keys like [ ] would be read as tags
            t = Text()
            for section, keys in sections:
                t.append(f"\n{section}\n", f"bold {ACCENT}")
                for k, what in keys:
                    t.append(f"  {k:<17}", "bold #ffffff")
                    t.append(what + "\n")
            return t
        vim = getattr(self.app, "vim", False)
        help_ = [(s, [(VIM_KEYS.get(k, k) if vim else k, w) for k, w in keys]) for s, keys in HELP]
        with Horizontal(id="help"):
            yield Static(column(help_[:3]))
            yield Static(column(help_[3:]) + Text(f"\n\nesc · {'?' if vim else 'h'} · q to close", DIM))

    def on_mount(self):
        self.query_one("#help").border_title = "keys"

    def on_click(self, event):
        if event.widget is self:
            self.dismiss(None)


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


class PickScreen(ModalScreen):
    """A short list to pick from (target drive, playlist…). Dismisses with the picked option's id, or None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]

    def __init__(self, title, head, options):
        super().__init__()
        self.title_, self.head, self.options = title, head, options  # options: [(id, markup label)]

    def compose(self):
        opts = [Option(Text.from_markup(self.head), disabled=True)]
        opts += [Option(Text.from_markup(label), id=oid) for oid, label in self.options]
        opts.append(Option(Text.from_markup(f"[{DIM}]✘ cancel[/]"), id="cancel"))
        yield OptionList(*opts, id="pick")

    def on_mount(self):
        box = self.query_one("#pick", OptionList)
        box.border_title = self.title_
        box.highlighted = 1
        box.focus()

    def on_option_list_option_selected(self, event):
        event.stop()
        self.dismiss(None if event.option.id == "cancel" else event.option.id)


class DupesScreen(ModalScreen):
    """Songs downloaded in several formats: pick the format to keep. Dismisses with it, or None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]

    def __init__(self, groups):
        super().__init__()
        self.groups = groups

    def compose(self):
        head = Text.from_markup(f"[b #ff5f5f]{len(self.groups)} songs are on disk in more than one format.[/]\n"
                                f"Which format do you keep? The other files of those songs are [b]deleted[/].\n"
                                f"[{DIM}]songs that don't have the chosen format are left alone · esc = cancel[/]\n")
        opts = [Option(head, disabled=True)]
        for fmt in FORMATS:
            have = [ks for ks in self.groups.values() if any(k.endswith("." + fmt) for k in ks)]
            if have:
                opts.append(Option(Text.from_markup(
                    f"keep [b]{FORMATS[fmt][0]}[/]  [{DIM}].{fmt}[/]  ·  {plural(len(have), 'song')}  ·  "
                    f"[#ff5f5f]deletes {plural(sum(len(ks) - 1 for ks in have), 'file')}[/]"), id=fmt))
        opts.append(Option(Text.from_markup(f"[{DIM}]✘ cancel[/]"), id="cancel"))
        yield OptionList(*opts, id="dupes")

    def on_mount(self):
        box = self.query_one("#dupes", OptionList)
        box.border_title = "remove duplicates"
        box.highlighted = 1
        box.focus()

    def on_option_list_option_selected(self, event):
        event.stop()
        self.dismiss(None if event.option.id == "cancel" else event.option.id)

class ExportScreen(ModalScreen):
    """x: tick what to export. Dismisses with the chosen EXPORTS keys (list), or None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel"), Binding("enter", "go", "export", priority=True)]

    def __init__(self, chosen, scope, where):
        super().__init__()
        self.chosen, self.scope, self.where = chosen, scope, where

    def compose(self):
        from ..export import EXPORTS
        with Vertical(id="exportbox"):
            yield Static(f"Export {escape(self.scope)} (songs without an analysis are analysed first) to "
                         f"[b]{escape(self.where)}[/]:")
            yield SelectionList(*[(label, key, key in self.chosen) for key, label in EXPORTS.items()], id="exports")
            yield Static("", id="exporterror")
            yield Static(f"[{DIM}][b]space[/] tick · [b]enter[/] export · [b]esc[/] cancel[/]")

    def on_mount(self):
        self.query_one("#exportbox").border_title = "export"
        self.query_one("#exports").focus()

    def action_go(self):
        what = self.query_one("#exports", SelectionList).selected
        if what:
            self.dismiss(what)
        else:
            self.query_one("#exporterror", Static).update("[#ff5f5f]tick at least one[/]")


class FormatMenu(ModalScreen):
    """Drop-down of audio formats with their tips, under the format button."""
    BINDINGS = [Binding("escape", "dismiss(None)", "close")]

    def __init__(self, current, right, top):
        super().__init__()
        self.current, self.right, self.top = current, right, top

    def compose(self):
        yield OptionList(*[Option(Text.from_markup(f"[b]{label}[/]  [{DIM}].{name}[/]\n[#808080]{tip}[/]\n"), id=name)
                           for name, (label, tip) in FORMATS.items()], id="menu")

    def on_mount(self):
        menu = self.query_one("#menu", OptionList)
        menu.styles.offset = (max(0, self.right - 72), self.top)
        menu.highlighted = list(FORMATS).index(self.current)
        menu.border_title = "format"
        menu.focus()

    def on_option_list_option_selected(self, event):
        event.stop()
        self.dismiss(event.option.id)

    def on_click(self, event):
        if event.widget is self:  # click outside the menu
            self.dismiss(None)


class SettingsScreen(ModalScreen):
    """Account + defaults (format, download folder, export folder). Dismisses with the new settings dict or None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]

    def __init__(self, fmt, out):
        super().__init__()
        self.fmt, self.out = fmt, out

    def compose(self):
        with Vertical(id="settings"):
            with Horizontal(classes="row"):
                yield Static("spotify", classes="label")
                yield Static("", id="account")
                yield Button("", id="account_btn")
            with Horizontal(classes="row"):
                yield Static("format", classes="label")
                yield Select([(f"{label}  .{name}", name) for name, (label, _) in FORMATS.items()],
                             value=self.fmt, allow_blank=False, id="sfmt")
            with Horizontal(classes="row"):
                yield Static("download folder", classes="label")
                yield Input(str(self.out), id="sout")
            with Horizontal(classes="row"):
                yield Static("export folder", classes="label")
                yield Input(settings().get("export", ""), placeholder=str(self.out), id="sexport")
            yield Static("rekordbox.xml + collection.nml go here · empty = the download folder", classes="hint")
            cfg = settings()
            with Horizontal(classes="row"):
                yield Static("windows paths", classes="label")
                yield Input(cfg.get("windows", ""), placeholder="empty = this computer's paths", id="swin")
            yield Static("for Windows: E: = same place on that drive (stick) · E:\\Music = this folder",
                         classes="hint")
            with Horizontal(classes="row"):
                yield Static("replaygain tags", classes="label")
                yield Select([("off · leave loudness alone", "off"), ("on · write ReplayGain when analysing", "on")],
                             value="on" if cfg.get("replaygain") else "off", allow_blank=False, id="srg")
            with Horizontal(classes="row"):
                yield Static("serato crates", classes="label")
                yield Select([("off", "off"), ("on · a crate per playlist where Serato keeps a library", "on")],
                             value="on" if cfg.get("serato") else "off", allow_blank=False, id="sserato")
            with Horizontal(classes="row"):
                yield Static("theme", classes="label")
                yield Select([(name, name) for name in THEMES], value=THEME, allow_blank=False, id="stheme")
            with Horizontal(classes="row"):
                yield Static("keys", classes="label")
                yield Select([("standard", "standard"), ("vim · j/k, gg/G, ctrl+d/u, V, /, counts", "vim")],
                             value="vim" if cfg.get("keys") == "vim" else "standard", allow_blank=False, id="skeys")
            yield Static("a new theme shows after a restart", classes="hint")
            with Horizontal(classes="row"):
                yield Static("djacked profile", classes="label")
                yield Button("import…", id="import_btn")
            yield Static("analyses + settings from another computer (made with x › profile)", classes="hint")
            with Horizontal(id="sbuttons"):
                yield Static(f"[{DIM}]{escape(str(SETTINGS))}[/]", id="spath")
                yield Button("cancel", id="cancel")
                yield Button("save", id="save")

    def on_mount(self):
        self.query_one("#settings").border_title = "settings"
        self.render_account()

    def on_screen_resume(self):  # back from the login dialog
        self.render_account()

    def render_account(self):
        self.query_one("#account", Static).update(
            "[b #5fd75f]logged in[/]" if self.app.login else f"[{DIM}]guest (public playlists only)[/]")
        self.query_one("#account_btn", Button).label = "log out" if self.app.login else "log in"

    def on_button_pressed(self, event):
        bid = event.button.id
        if bid == "account_btn":
            if self.app.login:
                logout()
                self.app.login_done("logout")
                self.render_account()
            else:
                self.app.action_login()
        elif bid == "import_btn":
            self.dismiss(None)
            self.app.action_import_profile()
        elif bid == "save":
            out = self.query_one("#sout", Input).value.strip() or "downloads"
            export = self.query_one("#sexport", Input).value.strip()
            if Path(out).expanduser().exists() and not Path(out).expanduser().is_dir():
                self.query_one("#spath", Static).update(f"✘ the download folder is a file: {escape(out)}")
                return
            if export and Path(export).expanduser().exists() and not Path(export).expanduser().is_dir():
                self.query_one("#spath", Static).update(f"✘ the export folder is a file: {escape(export)}")
                return
            win = self.query_one("#swin", Input).value.strip()
            try:
                windows_root(out, win)
            except (ValueError, OSError) as e:
                self.query_one("#spath", Static).update(f"✘ {escape(str(e))}")
                return
            self.dismiss({**settings(), "format": self.query_one("#sfmt", Select).value, "out": out, "windows": win,
                          "export": self.query_one("#sexport", Input).value.strip(),
                          "replaygain": self.query_one("#srg", Select).value == "on",
                          "serato": self.query_one("#sserato", Select).value == "on",
                          "theme": self.query_one("#stheme", Select).value, "keys": self.query_one("#skeys", Select).value})
        else:
            self.dismiss(None)
