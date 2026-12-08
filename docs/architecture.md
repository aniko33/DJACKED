# Architecture

```
src/djacked/
├── __main__.py     python -m djacked
├── cli.py          argparse subcommands (download, tui, login, logout, list, analyze, search) + Rich CLI
├── config.py       constants: paths, FORMATS, keys/Camelot, DJ feature names, section colours
├── logs.py         `djacked` logger (silent unless --log) + YtdlpLogger
├── util.py         Control (pause/stop), Stopped, safe(), mmss(), short(), JSON cache, settings, cues_text()
├── spotify.py      SpotAPI: sp_dc login/session, browser cookie import, my_playlists, load()
├── login_page.py   local 127.0.0.1 login page (import from browser / paste cookie)
├── features.py     ReccoBeats DJ features (energy, danceability, …), cached per track
├── tracks.py       track_label() and the file path of a track: <out>/<playlist>/<label>.<ext>
├── download.py     YouTube → SoundCloud search, match choice, yt-dlp download, parallel generator
├── tags.py         fields() + tag(): ID3 / MP4 / Vorbis / ffmpeg tags and cover art
├── analysis.py     decode, beat grid, downbeats, sections, tempo markers, hot cues (librosa)
├── library.py      djacked-library.json, installed songs, parallel analysis, export orchestration
├── rekordbox.py    rekordbox.xml writer (also read by DJUCED)
├── usb.py          drives, scan() of a stick/folder, playlist tree(), read/write M3U, song_info()
└── tui/
    ├── app.py        DjackedApp(DownloaderTab, AnalyzerTab, UsbTab, App): bindings, layout, tab switching,
    │                 event routing shared by the tabs, sorting/quick selects, clipboard, quit; run_tui()
    ├── downloader.py DownloaderTab mixin: account, playlist browser, loading, collection, deck, downloads
    ├── analyzer.py   AnalyzerTab mixin: installed songs + playlist filter, analyse, export, duplicates, re-pick
    ├── usb_tab.py    UsbTab mixin: drives, playlist tree, songs, new M3U, default folder
    ├── sorting.py    sort_value / sort_rows / camelot_match (pure, tested)
    ├── screens.py    pop-ups: Login, Confirm, Name, Quit, Choose (ambiguous match), FormatMenu, Help, Dupes, Settings
    ├── widgets.py    SelTable (DataTable with multi-selection), GRAPHICS (cover support)
    ├── theme.py      colours for markup (ACCENT, DIM…), meter/pct/cue_tags/cam_cell cell renderers
    ├── clipboard.py  PowerShell (Windows) / wl-copy / xclip / xsel / pbcopy
    └── css/          app.tcss (main window), screens.tcss (pop-ups); $dj-accent/$dj-dim = theme.ACCENT/DIM
```

Dependencies point downwards: `cli` and `tui` use everything; `download` → `library`, `tags`, `tracks`; `library` → `analysis`, `rekordbox`; `config`, `logs`, `util` depend on nothing in the package.

## Flow

1. **Load** (`spotify.load`): playlist id / URL / `liked` → `(name, [track dict])`, paged 343 at a time. `features.add_features` fills energy etc. from ReccoBeats (and BPM/key for Liked Songs, which Spotify doesn't give).
2. **Download** (`download.download`): a generator. Each track runs in a thread pool (`jobs`), and events `(pos, label, status)` come back through a queue: `start`, `NN%`, `ok`, `skip`, `FAILED: …`. Per track:
   - `find_audio` searches YouTube then SoundCloud. A *sure* match (±30 s and the song name in the title) wins; otherwise `choose(t, candidates)` decides (TUI: `ChooseScreen`; CLI: closest length within 30 s).
   - `fetch_audio` downloads to `<label>.part.<ext>`, `tags.tag` writes tags, then it is renamed. A finished file is never re-downloaded.
   - `library.remember` records the file in `djacked-library.json`.
   - `Control` makes pause/stop work: the yt-dlp progress hook calls `ctl.checkpoint()`, which blocks while paused and raises `Stopped`.
3. **Analyse** (`library.analyse_files`): files without a stored analysis go to a forkserver process pool (≤3) running `analysis.analyse`; results are written into the library.
4. **Export** (`rekordbox.write_rekordbox`, from `cli.cli_analyze` / `tui.analyzer.analyse_rows`): every analysed track in the library goes into `<out>/rekordbox.xml`.

The CLI (`cli.run_cli`) and the TUI (`tui.downloader.grab` / `tui.analyzer.analyse_rows`) are two front-ends over the same functions.

## TUI

`DjackedApp(source, out, fmt, login, jobs)` holds the state (`tracks`, `ctl`, `installed`, …). Slow work runs in `@work(thread=True)` workers, which update the UI with `call_from_thread`. `check_action` hides each tab's keys on the other tab. `run_tui` starts the forkserver **before** Textual replaces `sys.stderr`, or analysis workers fail with "bad value(s) in fds_to_keep".
