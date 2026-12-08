"""USB Manager tab: drives / any folder → playlist tree (folders, M3U) → songs; new M3U playlists; default folder."""
from pathlib import Path

from rich.markup import escape
from rich.text import Text
from textual import work
from textual.widgets import Input, Tree

from ..library import library
from ..tracks import best_key
from ..usb import drives, scan, song_info, tree, write_m3u
from ..util import mmss, safe, settings, short
from .screens import ConfirmScreen, NameScreen, plural
from .sorting import matches, sort_rows
from .theme import DIM, STATUS, cam_cell
from .widgets import SelTable


class UsbTab:
    """Mixin of DjackedApp (tui/app.py): this tab's methods; state lives on the app."""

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

    def action_usb_playlist(self):
        """p: new M3U playlist in the open drive/folder with the selected songs (none selected: the songs shown)."""
        if not self.usb_root or not self.usb_songs:
            self.say("open a drive or folder first, then select the songs for the playlist")
            return
        selected = sorted(self.query_one("#usbsongs", SelTable).selected)
        songs = [self.usb_songs[r] for r in selected] if selected else list(self.usb_songs)
        scope = f"the {plural(len(songs), 'selected song')}" if selected else f"all {plural(len(songs), 'song')} shown"
        root = self.usb_root

        def done(name):
            if not name:
                return
            path = root / f"{safe(name)}.m3u8"
            if path.exists():
                self.say(f"{short(path)} already exists: pick another name")
                return
            try:
                write_m3u(path, [(Path(t["path"]), t) for t in songs])
            except OSError as e:
                self.notify(f"can't write {short(path)}: {e}", severity="error")
                return
            self.open_usb(root, f"created {path.name} with {plural(len(songs), 'song')}")
        self.push_screen(NameScreen("new playlist", f"An M3U playlist with {escape(scope)}, saved in "
                                    f"[b]{escape(short(root))}[/] (in the order shown).", "playlist name"), done)

    def action_focus_usbpath(self):
        self.query_one("#usbpath", Input).focus()

    @work(thread=True, exclusive=True, group="usbscan")
    def open_usb(self, root, note=""):
        """Worker: find the playlists on a drive/folder, show them as a folder tree, then show 'all songs'."""
        self.usb_gen += 1
        self.call_from_thread(self.say, f"scanning {short(root)}…")
        try:
            lists, rekordbox = scan(root)
        except OSError as e:
            self.call_from_thread(self.say, f"can't read {short(root)}: {e}")
            return

        nlists = len(lists) - 1
        top = tree(lists, root)  # also appends an entry per folder that only has subfolders

        def label(i, name):
            return Text.assemble(name, (f"  {len(lists[i][1])}", DIM))

        def add(parent, node):  # folders first, then M3U files (▤), by name
            for name, c in sorted(node["children"].items(), key=lambda kv: (kv[0].startswith("▤"), kv[0].lower())):
                if c["children"]:
                    add(parent.add(label(c["index"], name), data=c["index"], expand=True), c)
                else:
                    parent.add_leaf(label(c["index"], name), data=c["index"])

        def show():
            self.usb_root, self.usb_lists, self.usb_nlists = Path(root), lists, nlists
            box = self.query_one("#usblists", Tree)
            box.clear()
            box.root.add_leaf(label(0, lists[0][0]), data=0)
            if top["index"] is not None:
                box.root.add_leaf(label(top["index"], "(top folder)"), data=top["index"])
            add(box.root, top)
            box.border_title = f"playlists · {short(root)}"
            self.head()
            self.say((note + " · " if note else "") + f"{nlists} playlists, {len(lists[0][1])} songs"
                     + (" · rekordbox export found: its own playlists (export.pdb) aren't read, its folders are" if rekordbox else "")
                     + " · ↑↓ in the playlists shows their songs, enter folds a folder")
            box.cursor_line = 0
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

        lib = library(self.usb_root)  # read each time: the Analyzer may have analysed songs since

        def analysis(s):
            try:
                return (lib.get(s.relative_to(self.usb_root).as_posix()) or {}).get("analysis")
            except ValueError:  # M3U entry outside the open folder
                return None
        found = {str(s): analysis(s) for s in songs}

        def show():
            if gen == self.usb_gen:
                self.usb_an = found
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
        self.usb_songs = (sort_rows(self.usb_order, *s, lambda t: (t, self.usb_an.get(t["path"]), {"n": pos[id(t)], "fmt": t["fmt"], "cues": int(t["cues"])}))
                          if s else list(self.usb_order))
        if spec := self.filters["usbsongs"]:  # ctrl+f: new = no hot cues in the file yet
            self.usb_songs = [t for t in self.usb_songs
                              if matches(spec, t, self.usb_an.get(t["path"]), new=not t["cues"], cues=t["cues"])]
        table.clear(columns=True)
        table.reset()
        title_w, artist_w = self.text_widths(70, panes=38)
        for label, key, w in (("#", "n", None), ("title", "title", title_w), ("artist", "artist", artist_w), ("folder", "pl", 16),
                              ("bpm", "bpm", None), ("key", "key", None), ("cam", "cam", None), ("time", "time", None),
                              ("fmt", "fmt", None), ("cues", "cues", None)):
            self.col(table, label, key, w)
        for i, t in enumerate(self.usb_songs):
            table.add_row(str(pos[id(t)] + 1), t["name"], ", ".join(t["artists"]), t.get("playlist", ""),
                          f"{t['bpm']:.0f}" if t["bpm"] else "-", best_key(t, self.usb_an.get(t["path"])) or "-", cam_cell(t, self.usb_an.get(t["path"])),
                          mmss(t["duration"]) if t["duration"] else "-", t["fmt"], STATUS["ok"] if t["cues"] else "-", key=str(i))
        self.restore(table, [i for i, t in enumerate(self.usb_songs) if id(t) in keep],
                     next((i for i, t in enumerate(self.usb_songs) if t is cursor), None))
