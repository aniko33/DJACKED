"""Analyzer tab: installed songs (filtered by playlist), analyse (grid + hot cues), export rekordbox.xml, duplicates, re-pick."""
from pathlib import Path

from rich.markup import escape
from rich.text import Text
from textual import work
from textual.widgets import ProgressBar, Static

from ..analysis import VERSION
from ..config import FEATURES, SECTION_COLORS, SECTION_TAGS
from ..download import repick
from ..library import analyse_files, duplicates, folder, installed, remove_duplicates
from ..logs import log
from ..export import chosen_exports, export_all, summary
from ..tracks import best_key, track_label
from ..util import Control, cues_text, mmss, save_settings, settings, short, windows_root, xml_path
from .screens import ConfirmScreen, DupesScreen, ExportScreen, plural
from .sorting import matches, sort_rows
from .theme import DIM, cam_cell, cue_tags, feat_cell
from .widgets import SelTable


class AnalyzerTab:
    """Mixin of DjackedApp (tui/app.py): this tab's methods; state lives on the app."""

    def action_select_unanalysed(self):
        """n (Analyzer): every song not analysed (or analysed by an older version)."""
        self.select_rows("atable", [i for i, (_, _, a) in enumerate(self.installed) if (a or {}).get("version") != VERSION],
                         "songs not analysed")

    def refresh_analyzer(self, stems=None):
        """Re-scan the output folder and rebuild the Analyzer table, keeping the selection and cursor (by file; with
        stems = the selected songs by name without extension, so a song whose other format was deleted stays picked)."""
        if self.exporting:  # rows are being updated by the running analysis
            return
        table = self.query_one("#atable", SelTable)
        picked = {self.installed[r][0] for r in table.selected if r < len(self.installed)}
        cursor = self.installed[table.cursor_row][0] if 0 <= table.cursor_row < len(self.installed) else None
        self.ainstalled = installed(self.out)  # folder order; self.installed is the sorted view
        if stems is not None:
            picked = {k for k, *_ in self.ainstalled if k.rsplit(".", 1)[0] in stems}
            cursor = next((k for k, *_ in self.ainstalled if cursor and k.rsplit(".", 1)[0] == cursor.rsplit(".", 1)[0]), None)
        counts = {}
        for key, *_ in self.ainstalled:
            counts[folder(key)] = counts.get(folder(key), 0) + 1
        self.afolders = [None, *sorted(counts, key=str.lower)]
        if self.afilter not in self.afolders:  # that playlist folder is gone
            self.afilter = None
        side = self.query_one("#aplaylists", SelTable)
        side.clear()
        side.add_row(Text.assemble("★ all songs", (f"  {len(self.ainstalled)}", DIM)))
        for name in self.afolders[1:]:
            side.add_row(Text.assemble(name or "(top folder)", (f"  {counts[name]}", DIM)))
        side.move_cursor(row=self.afolders.index(self.afilter))
        self.fill_analyzer(picked, cursor)
        table.border_title = f"installed songs in {short(self.out)} · x exports to {short(xml_path(self.out))}"
        self.analyzer_status()
        self.render_ainfo(table.cursor_row if self.installed else None)

    def analyzer_status(self):
        todo = sum(1 for *_, a in self.installed if (a or {}).get("version") != VERSION)  # new, or from an older djacked
        self.say((f"{todo} not analysed yet · A analyses them (selected, or all)" if todo else "everything is analysed · x exports · A re-analyses")
                 if self.installed else "nothing downloaded yet · download in the 1 Downloader tab")

    def fill_analyzer(self, keep=(), cursor=None):
        """(Re)build the Analyzer rows in the current sort; keep/cursor = file keys to keep selected / land on."""
        table = self.query_one("#atable", SelTable)
        s = self.sort["atable"]
        rows = [r for r in self.ainstalled if self.afilter is None or folder(r[0]) == self.afilter]
        pos = {row[0]: i for i, row in enumerate(rows)}
        if spec := self.filters["atable"]:  # ctrl+f: new = not analysed (by this version)
            rows = [r for r in rows if matches(spec, r[1], r[2], new=(r[2] or {}).get("version") != VERSION)]
        self.installed = (sort_rows(rows, *s, lambda row: (*row[1:], {"#": pos[row[0]], "fmt": Path(row[0]).suffix}))
                          if s else rows)
        table.clear(columns=True)  # rebuilt on every visit (reset() only clears the selection)
        table.reset()
        title_w, artist_w = self.text_widths(100, panes=32)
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

    def pick_afilter(self, row):
        """Analyzer side list: show only one playlist folder's songs (row 0 = all)."""
        if not 0 <= row < len(self.afolders) or self.afolders[row] == self.afilter:
            return
        if self.exporting:  # the running analysis addresses rows by position
            self.say("switching playlists waits until the running job is finished")
            self.query_one("#aplaylists", SelTable).move_cursor(row=self.afolders.index(self.afilter))
            return
        self.afilter = self.afolders[row]
        self.fill_analyzer()
        self.render_ainfo(0 if self.installed else None)
        self.analyzer_status()
        self.head()

    def render_ainfo(self, row):
        """Analyzer panel for one row: grid and hot cues."""
        info = self.query_one("#ainfo", Static)
        if row is None or not 0 <= row < len(self.installed):
            if self.ainstalled and self.filters["atable"]:  # songs are there, the filter hides them all
                info.update(f"\n[{DIM}]no song matches the filter “{escape(self.filter_text['atable'])}”: "
                            "ctrl+f to change it, empty clears[/]")
            else:
                info.update(f"\n[{DIM}]no downloads yet in {escape(str(Path(self.out).resolve()))}: use the downloader tab (1)[/]")
            return
        key, t, a = self.installed[row]
        if a:
            grid = (f"[b]{a['bpm']:.1f}[/] BPM · " + ("constant grid" if len(a["tempo"]) == 1 else f"{len(a['tempo'])} tempo markers")
                    + (f" · [b]{a['meter']}/4[/]" if a.get("meter", 4) != 4 else "")
                    if a["bpm"] else "no beat found")
        else:
            grid = f"[{DIM}]not analysed · A analyse[/]"
        legend = "  ".join(f"[b {SECTION_COLORS[lab]}]{tag}[/] [{DIM}]{lab.lower()}[/]" for lab, tag in SECTION_TAGS.items())
        loud = (a or {}).get("loudness") or {}
        loud = f"   [{DIM}]LOUD[/] [b]{loud['lufs']:.1f}[/] LUFS" if loud.get("lufs") is not None else ""
        loops = "  ".join(f"{lab.split()[0].lower()} {mmss(s0)}–{mmss(s1)}" for s0, s1, lab in (a or {}).get("loops", []))
        info.update(f"[b #ffffff]{escape(t['name'])}[/]  [#9e9e9e]{escape(', '.join(t['artists']))}[/]  [{DIM}]{escape(key)}[/]\n"
                    f"[{DIM}]GRID[/] {grid}   [{DIM}]KEY[/] [b]{best_key(t, a) or '-'}[/]{loud}"
                    + (f"   [{DIM}]LOOPS[/] {loops}" if loops else "") + "\n\n"
                    f"[{DIM}]CUES[/] " + (cues_text(a) if a else f"[{DIM}]-[/]") + "\n"
                    f"[{DIM}]hot cue letters:[/] {legend}")

    def action_analyse(self, xml=False):
        """A: analyse what has no analysis; songs that have one (older version, or all of them when nothing is
        missing) are re-analysed only after a yes in a pop-up. x (xml=True) analyses only what has none, then exports."""
        if not self.installed or self.exporting:
            return
        selected = sorted(self.query_one("#atable", SelTable).selected)
        rows = selected or list(range(len(self.installed)))
        scope = f"{len(rows)} selected" if selected else f"all {len(rows)} songs"
        def part(some):  # the message names what actually runs
            return scope if len(some) == len(rows) else plural(len(some), "song")
        if xml:  # x: pick what to export (remembered), then analyse what has no analysis and export
            def go(what):
                if what:
                    save_settings(settings() | {"exports": what})
                    self.start_analysis(rows, what, False, scope)
            return self.push_screen(ExportScreen(chosen_exports(settings()), scope, short(xml_path(self.out).parent)), go)
        missing = [r for r in rows if not self.installed[r][2]]
        redo = [r for r in rows if (self.installed[r][2] or {}).get("version") != VERSION and r not in missing]
        redo = redo or ([] if missing else rows)  # all analysed and current: A means "do them again"
        if not redo:
            return self.start_analysis(missing, False, False, part(missing))
        why = ("analysed by an older version of djacked" if any((self.installed[r][2] or {}).get("version") != VERSION
                                                              for r in redo) else "already analysed")
        body = (f"Re-analyse {plural(len(redo), 'song')} ({why})?\nTheir beat grid and hot cues are replaced, "
                f"in djacked's library and in the files' Serato cues.")
        if missing:
            body += f"\n{plural(len(missing), 'song')} without an analysis are analysed either way."
        def answered(yes):
            todo = sorted(missing + redo) if yes else missing
            if todo:
                self.start_analysis(todo, False, True, part(todo))
            else:
                self.say("nothing re-analysed")
        self.push_screen(ConfirmScreen("re-analyse", body), answered)

    def start_analysis(self, rows, xml, force, scope):
        self.exporting = True
        self.busy(True)
        self.head()
        self.analyse_rows(rows, xml, force, scope)

    def action_export(self):
        self.action_analyse(xml=True)

    @work(thread=True)
    def analyse_rows(self, rows, xml, force=False, scope=""):
        """Worker: analyse the given Analyzer rows, update their cells; xml = the EXPORTS keys to write after (or False)."""
        bar, table = self.query_one("#progress", ProgressBar), self.query_one("#atable", SelTable)

        def progress(done, total, label, err):
            self.call_from_thread(bar.update, total=total, progress=done)
            if label is not None:
                self.call_from_thread(self.say, f"analysing {done}/{total} ({scope}) · {'✘ ' + err if err else '✔'} {label}")
        self.call_from_thread(self.say, f"{'exporting' if xml else 'analysing'} {scope}: beat grids & cues…")
        try:
            entries = [self.installed[r][:2] for r in rows]
            lib, failed = analyse_files(entries, self.out, progress, force, replaygain=bool(settings().get("replaygain")),
                                         stop=self.stopping, old=not xml)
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
                win = windows_root(self.out, settings().get("windows"))
                written = export_all(lib, Path(self.out), path, what=xml, win=win)
                msg = (f"exported {scope} ({len(lib)} tracks) → {short(path.parent)}: {summary(written)}"
                       + (f" · paths for Windows: {win}" if win else ""))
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
            table = self.query_one("#atable", SelTable)
            stems = {self.installed[r][0].rsplit(".", 1)[0] for r in table.selected if r < len(self.installed)}
            gone = remove_duplicates(self.out, keys, fmt)
            self.refresh_analyzer(stems)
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
