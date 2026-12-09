"""Downloader tab: Spotify account + playlist browser, loading playlists, the collection, deck, downloads."""
import io
import json
from pathlib import Path

import requests
from PIL import Image as PILImage
from rich.markup import escape
from rich.text import Text
from textual import work
from textual.widgets import Input, ProgressBar, Static

from ..config import FEATURES, FORMATS
from ..download import download
from ..features import add_features
from ..library import library
from ..logs import log
from ..spotify import load, my_playlists, playlist_id
from ..tracks import track_file
from ..util import Control, Stopped, cache_get, cache_put, mmss, safe, short
from .screens import ConfirmScreen
from .sorting import matches, sort_rows
from .theme import DIM, STATUS, cam_cell, feat_cell, meter
from .widgets import GRAPHICS, CoverImage, SelTable


class DownloaderTab:
    """Mixin of DjackedApp (tui/app.py): this tab's methods; state lives on the app."""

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

    def idle_message(self):
        """What to do next, for the status line when nothing is running."""
        if not self.tracks:
            return ("pick a playlist in the browser (enter) or paste a link (/)" if self.login
                    else "paste a public playlist link (/), or press l to log in for your own playlists")
        return "space select · d downloads the selection (or asks before downloading everything)"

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

    def action_focus_source(self):
        self.query_one("#source", Input).focus()

    def action_jobs(self, step, mode=None):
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

    def load_sources(self, sources):
        """Load one or more playlists into the collection (ignored while a load or download runs)."""
        if self.loading:
            return
        if self.ctl:
            self.notify("stop the download first (D)", severity="warning")
            return
        try:  # here, not in the worker: an exception there would close the app
            for src in sources:
                playlist_id(src)
        except ValueError as e:
            self.say(str(e))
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
        table = self.query_one("#tracks", SelTable)
        keep_ids, cursor_id = set(), None
        if title == self.title_ and self.tracks:  # the same playlist again (fresh copy from Spotify): keep the picks
            keep_ids = {self.tracks[r]["id"] for r in table.selected if r < len(self.tracks)}
            if 0 <= table.cursor_row < len(self.tracks):
                cursor_id = self.tracks[table.cursor_row]["id"]
        self.title_, self.order, self.multi = title, tracks, multi
        # kept beside the tracks, not in them: they're also the cached copy
        self.on_disk = {id(t) for t in tracks if track_file(self.out, t)}
        self.estimates = self.local_estimates(tracks)
        self.fill_tracks({id(t) for t in tracks if t["id"] in keep_ids}, next((t for t in tracks if t["id"] == cursor_id), None))
        self.head()
        self.say(self.idle_message())
        self.query_one("#tracks", SelTable).focus()

    def local_estimates(self, tracks):
        """{id(track): analysis} for downloaded tracks without ReccoBeats features: their local feature estimates
        (from the Analyzer) fill the energy/danceability… columns, grey italic like there."""
        missing = [t for t in tracks if id(t) in self.on_disk and not t["features"]]
        if not missing:
            return {}
        try:
            lib, out = library(self.out), Path(self.out)
        except (OSError, ValueError):  # unreadable library: the estimates are a nice-to-have, the playlist must show
            log.warning("unreadable library in %s: no local estimates", self.out)
            return {}
        found = {}
        for t in missing:
            if (f := track_file(out, t)) and (a := (lib.get(f.relative_to(out).as_posix()) or {}).get("analysis")):
                found[id(t)] = a
        return found

    def fill_tracks(self, keep=(), cursor=None):
        """(Re)build the collection rows in the current sort; keep = tracks to leave selected, cursor = track to land on."""
        s = self.sort["tracks"]
        pos = {id(t): i for i, t in enumerate(self.order)}
        self.tracks = (sort_rows(self.order, *s, lambda t: (t, None, {"n": pos[id(t)], "st": int(id(t) in self.on_disk)}))
                       if s else list(self.order))
        if spec := self.filters["tracks"]:  # ctrl+f: new = not on disk yet
            self.tracks = [t for t in self.tracks if matches(spec, t, self.estimates.get(id(t)), new=id(t) not in self.on_disk)]
        self.setup_columns(self.multi)
        table = self.query_one("#tracks", SelTable)
        table.reset()
        for i, t in enumerate(self.tracks):
            cells = [str(pos[id(t)] + 1), STATUS["ok"] if id(t) in self.on_disk else "", t["name"], ", ".join(t["artists"])]
            table.add_row(*cells, *([t["playlist"]] if self.multi else []), str(round(t["bpm"])) if t["bpm"] else "-",
                          t["key"] or "-", cam_cell(t), mmss(t["duration"]),
                          *(feat_cell(t, self.estimates.get(id(t)), k) for k, _ in FEATURES), key=str(i))
        table.border_title = (f"collection · {self.title_} · ✔ {len(self.on_disk)}/{len(self.order)} on disk"
                              + (f" · filter: {len(self.tracks)} shown" if self.filters["tracks"] else ""))
        self.restore(table, [i for i, t in enumerate(self.tracks) if id(t) in keep],
                     next((i for i, t in enumerate(self.tracks) if t is cursor), None))

    def action_select_new(self):
        """n (Downloader): every track not on disk yet."""
        self.select_rows("tracks", [i for i, t in enumerate(self.tracks) if id(t) not in self.on_disk], "tracks not on disk")

    def render_deck(self, t):
        """Deck panel: title, BPM/key/Camelot, DJ feature meters, cover."""
        info = self.query_one("#deckinfo", Static)
        if t is None:
            info.update(f"\n[{DIM}]no playlist loaded · pick one in the browser (enter) or paste a link (/)[/]")
            return
        f = t["features"]
        est = not f and ((self.estimates.get(id(t)) or {}).get("features") or {})
        f = f or est or {}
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
            if est:
                lines[-1] += f"   [{DIM}]est. (local analysis)[/]"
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
            shown = f"the {len(self.tracks)} shown (filter) of " if self.filters["tracks"] else ""
            body = (f"Download [b]{new}[/] new tracks of {shown}[b]{escape(self.title_)}[/] as {FORMATS[self.fmt][0]}?\n"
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
        table, bar = self.query_one("#tracks", SelTable), self.query_one("#progress", ProgressBar)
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
