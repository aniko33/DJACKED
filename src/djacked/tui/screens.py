"""Pop-up screens: Spotify login, confirmations (quit, big downloads), download chooser, format menu, settings."""
import threading
import webbrowser

from rich.markup import escape
from rich.text import Text
from textual import work
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Select, Static
from textual.widgets.option_list import Option

from ..config import FORMATS, SETTINGS
from ..login_page import start_login_server
from ..logs import log
from ..spotify import logout, save_login
from ..util import settings
from ..tracks import track_label
from ..util import mmss
from .theme import ACCENT, DIM


class LoginScreen(ModalScreen):
    """Login dialog: opens the local login page, or takes a pasted sp_dc cookie. Dismisses with the login or "logout"."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]
    CSS = f"""
    LoginScreen {{ align: center middle; background: #000000 70%; }}
    #dialog {{ width: 84; height: auto; padding: 1 2; background: #141414; border: solid {ACCENT}; }}
    #dialog Static {{ margin-bottom: 1; }}
    #cookie {{ height: 1; border: none; padding: 0 1; background: #262626; }}
    #cookie:focus {{ background: #303a37; }}
    #buttons {{ height: 1; margin-top: 1; }}
    #buttons Button {{ margin-right: 1; min-width: 10; border: none; height: 1; padding: 0 2; background: #303030; }}
    #buttons #page {{ background: {ACCENT}; color: #0c0c0c; text-style: bold; }}
    #msg {{ color: #ff5f5f; height: auto; margin: 0; }}
    """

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
    CSS = f"""
    ConfirmScreen {{ align: center middle; background: #000000 60%; }}
    #confirmbox {{ width: 64; height: auto; padding: 1 2; background: #141414; border: solid {ACCENT}; }}
    """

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


class QuitScreen(ModalScreen):
    """Ctrl+C confirmation; warns when a download would be interrupted."""
    BINDINGS = [Binding("escape", "dismiss(False)", "stay"), Binding("n", "dismiss(False)", "stay"),
                Binding("q", "dismiss(True)", "quit")]
    CSS = """
    QuitScreen { align: center middle; background: #000000 60%; }
    #quitbox { width: 60; height: auto; padding: 1 2; background: #141414; border: solid #ff5f5f; }
    """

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
    CSS = """
    ChooseScreen { align: center middle; background: #000000 60%; }
    #choose { width: 110; height: auto; max-height: 32; background: #141414; border: solid #f0c674; padding: 0 1; }
    #choose > .option-list--option-highlighted { background: #1d3b53; color: #ffffff; text-style: none; }
    """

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
    ("general", [("1 · 2 · 3", "Downloader · Analyzer · USB tab"), ("h", "this help"), ("=", "settings: login, format, folders"),
                 ("l", "log in to Spotify"), ("ctrl+v", "paste"), ("q · ctrl+c", "quit")]),
    ("select (every tab)", [("space", "select / unselect, cursor moves down"), ("shift+↑↓", "range (from a selected row: deselects)"),
                            ("mouse drag", "range, like shift+↑↓"), ("home/end · g/G", "first / last row"),
                            ("shift+pgup/pgdn", "range by a page"), ("shift+home/end", "range to the top / end"),
                            ("ctrl+click", "select / unselect"),
                            ("a", "select all / none"), ("esc", "clear the selection"),
                            ("n", "select what's left to do"),
                            ("c", "select tracks that mix with this one")]),
    ("sort (every tab)", [("s · S", "sort by the next · previous column"), ("[ · ]", "ascending ▲ · descending ▼"),
                          ("ctrl+s", "back to the original order (#)"), ("click a header", "sort by it, again to reverse")]),
    ("downloader", [("/", "type or paste a playlist link"), ("enter", "load the picked playlist(s)"),
                    ("d", "download selected · again = pause"), ("D", "stop the download"),
                    ("f · F", "next · previous format"), ("j · J", "more · fewer parallel downloads")]),
    ("usb manager", [("enter", "open the drive under the cursor"), ("/", "open any folder by path"),
                     ("r", "look for drives again"), ("u", "use it as download + export folder"), ("↑↓ playlists", "show that playlist's songs")]),
    ("analyzer", [("A", "analyse: grid, key, hot cues"),
                  ("x", "export rekordbox.xml"), ("p", "re-pick this song's source"),
                  ("X", "remove duplicates: keep one format")]),
]


class HelpScreen(ModalScreen):
    """Every key, grouped (the footer only shows the main ones)."""
    BINDINGS = [Binding("escape,h,q", "dismiss(None)", "close")]
    CSS = f"""
    HelpScreen {{ align: center middle; background: #000000 60%; }}
    #help {{ width: 120; max-width: 95%; height: auto; max-height: 95%; padding: 0 2 1 2; background: #141414; border: solid {ACCENT}; }}
    #help Static {{ width: 1fr; }}
    """

    def compose(self):
        def column(sections):  # plain Text, not markup: keys like [ ] would be read as tags
            t = Text()
            for section, keys in sections:
                t.append(f"\n{section}\n", f"bold {ACCENT}")
                for k, what in keys:
                    t.append(f"  {k:<17}", "bold #ffffff")
                    t.append(what + "\n")
            return t
        with Horizontal(id="help"):
            yield Static(column(HELP[:3]))
            yield Static(column(HELP[3:]) + Text("\n\nesc · h · q to close", DIM))

    def on_mount(self):
        self.query_one("#help").border_title = "keys"

    def on_click(self, event):
        if event.widget is self:
            self.dismiss(None)


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


class DupesScreen(ModalScreen):
    """Songs downloaded in several formats: pick the format to keep. Dismisses with it, or None."""
    BINDINGS = [Binding("escape", "dismiss(None)", "cancel")]
    CSS = """
    DupesScreen { align: center middle; background: #000000 60%; }
    #dupes { width: 76; height: auto; max-height: 24; background: #141414; border: solid #ff5f5f; padding: 0 1; }
    #dupes > .option-list--option-highlighted { background: #1d3b53; color: #ffffff; text-style: none; }
    """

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

class FormatMenu(ModalScreen):
    """Drop-down of audio formats with their tips, under the format button."""
    BINDINGS = [Binding("escape", "dismiss(None)", "close")]
    CSS = f"""
    FormatMenu {{ background: transparent; }}
    #menu {{ width: 72; height: auto; max-height: 30; background: #141414; border: solid {ACCENT}; padding: 0 1; }}
    #menu > .option-list--option-highlighted {{ background: #1d3b53; color: #ffffff; text-style: none; }}
    """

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
    # rekordbox-preferences style: one line per setting, label column on the left, flat 1-row controls
    CSS = f"""
    SettingsScreen {{ align: center middle; background: #000000 70%; }}
    #settings {{ width: 100; max-width: 95%; height: auto; padding: 1 2; background: #141414; border: solid {ACCENT}; }}
    #settings .row {{ height: 1; margin-bottom: 1; }}
    #settings .label {{ width: 18; color: #9e9e9e; }}
    #settings .hint {{ height: 1; margin: 0 0 1 18; color: {DIM}; }}
    #settings Input {{ width: 1fr; height: 1; border: none; padding: 0 1; background: #262626; }}
    #settings Input:focus {{ background: #303a37; }}
    #sfmt {{ width: 1fr; }}
    #sfmt > SelectCurrent {{ height: 1; border: none; padding: 0 1; background: #262626; }}
    #sfmt:focus > SelectCurrent {{ background: #303a37; }}
    #account {{ width: 1fr; }}
    #settings Button {{ height: 1; min-width: 10; border: none; padding: 0 2; margin-left: 1; background: #303030; }}
    #settings Button:focus {{ text-style: bold; background: #404040; }}
    #sbuttons {{ height: 1; margin-top: 1; align-horizontal: right; }}
    #spath {{ width: 1fr; }}
    #sbuttons #save {{ background: {ACCENT}; color: #0c0c0c; text-style: bold; }}
    """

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
            yield Static("rekordbox.xml goes here · empty = the download folder", classes="hint")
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
        elif bid == "save":
            out = self.query_one("#sout", Input).value.strip() or "downloads"
            self.dismiss({"format": self.query_one("#sfmt", Select).value, "out": out,
                          "export": self.query_one("#sexport", Input).value.strip()})
        else:
            self.dismiss(None)
