"""USB Manager tab: drives / any folder → playlist tree (folders, M3U) → songs; new M3U playlists; default folder."""
from pathlib import Path

from rich.markup import escape
from rich.text import Text
from textual import work
from textual.widgets import Input, ProgressBar, Tree

from ..library import library
from ..logs import log
from ..tracks import best_key
from ..usb import append_m3u, copy_songs, drives, scan, song_info, tree, write_m3u
from ..util import mmss, safe, settings, short, windows_root
from .screens import ConfirmScreen, NameScreen, PickScreen, plural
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
                f"rekordbox.xml  {escape(short(old_export))} → [b]{escape(short(target))}[/]\n")
        try:
            win = windows_root(target, cfg.get("windows"))
        except ValueError:
            win = None
        body += (f"song paths     for Windows: [b]{escape(str(win))}[/]" if win
                 else "song paths     this computer's · for a Windows PC set settings (=) › windows paths to its drive letter, e.g. E:")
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

    def usb_picked(self):
        """(songs, scope words, playlist name) for C / m: the selected songs, or every song shown."""
        selected = sorted(self.query_one("#usbsongs", SelTable).selected)
        songs = [self.usb_songs[r] for r in selected] if selected else list(self.usb_songs)
        scope = f"the {plural(len(songs), 'selected song')}" if selected else f"all {plural(len(songs), 'song')} shown"
        name = self.usb_lists[self.usb_shown][0] if 0 <= self.usb_shown < len(self.usb_lists) else ""
        name = name.removeprefix("▤ ").removeprefix("◆ ").removeprefix("★ ").rsplit("/", 1)[-1]
        return songs, scope, (None if name in ("all songs", "(top folder)") else name)

    def action_usb_copy(self):
        """C: copy the selected (or shown) songs to another drive or folder; analyses and the playlist come along."""
        if not self.usb_root or not self.usb_songs:
            self.say("open a drive or folder first (the download folder ⌂ is in the list), then pick songs")
            return
        if self.copying:
            self.say("a copy is already running")
            return
        songs, scope, name = self.usb_picked()
        found = drives()  # once: the indices below point into it
        opts = [(str(i), f"[b]{escape(label)}[/]  [{DIM}]{escape(usage)}[/]") for i, (label, p, usage) in enumerate(found)
                if Path(p).resolve() != self.usb_root.resolve()]
        opts.append(("folder", f"another folder… [{DIM}](type its path)[/]"))
        head = (f"Copy {escape(scope)} from [b]{escape(short(self.usb_root))}[/] to:\n"
                f"[{DIM}]same folders as here · songs already there are skipped · hot cues / analyses come along"
                + (f" · playlist [b]{escape(name)}[/] too" if name else "") + "[/]\n")

        def picked(oid):
            if oid == "folder":
                self.push_screen(NameScreen("copy to a folder", "Path of the folder to copy to:", "/media/me/STICK"),
                                 lambda path: path and self.start_copy(songs, Path(path).expanduser(), name))
            elif oid is not None:
                self.start_copy(songs, Path(found[int(oid)][1]), name)
        if len(opts) == 1:  # only "another folder…"
            head += f"[{DIM}]no other drive plugged in: plug one in, or pick a folder[/]\n"
        self.push_screen(PickScreen("copy to", head, opts), picked)

    def start_copy(self, songs, dest, name):
        if not dest.is_dir():
            self.say(f"not a folder: {dest}")
            return
        self.copying = True
        self.busy(True)
        self.copy_worker([Path(t["path"]) for t in songs], {t["path"]: t for t in songs}, self.usb_root, dest, name)

    @work(thread=True, exclusive=True, group="usbcopy")
    def copy_worker(self, paths, tracks, src, dest, name):
        bar = self.query_one("#progress", ProgressBar)
        counts = {"copied": 0, "same": 0, "failed": 0}
        try:
            for done, total, s, status in copy_songs(paths, src, dest, name, tracks, serato=bool(settings().get("serato"))):
                counts["failed" if status.startswith("FAILED") else status] += 1
                self.call_from_thread(bar.update, total=total, progress=done)
                self.call_from_thread(self.say, f"copying {done}/{total} to {short(dest)} · {s.name}"
                                      + (f" · ✘ {status[8:]}" if status.startswith("FAILED") else ""))
            msg = (f"copied {counts['copied']} to {short(dest)}" + (f", {counts['same']} were already there" if counts["same"] else "")
                   + (f", ✘ {counts['failed']} failed" if counts["failed"] else "") + (f" · playlist {escape(safe(name))}.m3u8" if name else ""))
        except Exception as e:  # no space (checked before anything is copied), the drive pulled out, …
            log.exception("copy to %s", dest)
            msg = (f"copy stopped after {sum(counts.values())} songs: {e}" if sum(counts.values())
                   else f"copy not started: {e}")
        finally:
            self.copying = False  # never leave the app 'busy' after a crash in the copy
            self.call_from_thread(self.busy, False)
        self.call_from_thread(self.say, msg)

    def action_usb_add_m3u(self):
        """m: add the selected (or shown) songs to one of the M3U playlists found on this drive/folder."""
        if not self.usb_root or not self.usb_songs:
            self.say("open a drive or folder first, then select the songs to add")
            return
        m3us = [(i, where) for i, (_, _, where) in enumerate(self.usb_lists)
                if where is not None and where.suffix.lower() in (".m3u", ".m3u8") and where.is_file()]
        if not m3us:
            self.say("no M3U playlist here yet: p makes a new one")
            return
        songs, scope, _ = self.usb_picked()

        def picked(oid):
            if oid is None:
                return
            path = self.usb_lists[int(oid)][2]
            try:
                n = append_m3u(path, [(Path(t["path"]), t) for t in songs])
            except OSError as e:
                self.notify(f"can't write {short(path)}: {e}", severity="error")
                return
            self.open_usb(self.usb_root, f"added {plural(n, 'song')} to {path.name}"
                          + (f" ({len(songs) - n} were in it)" if n < len(songs) else ""))
        opts = [(str(i), f"▤ [b]{escape(where.stem)}[/]  [{DIM}]{len(self.usb_lists[i][1])} songs · "
                 f"{escape(str(where.parent.relative_to(self.usb_root)) if where.is_relative_to(self.usb_root) else str(where.parent))}[/]")
                for i, where in m3us]
        self.push_screen(PickScreen("add to playlist", f"Add {escape(scope)} to:\n[{DIM}]songs already in it are skipped[/]\n",
                                    opts), picked)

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
                     + (" · rekordbox export: its playlists are under ◆ rekordbox" if rekordbox else "")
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
        self.usb_shown = index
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
