# DJACKED — roadmap

## Done
- [x] Download public playlists of any length (SpotAPI), no Premium
- [x] Account login via local login page (import from browser or paste `sp_dc`), list playlists, Liked Songs — import from the real Chromium profile verified by the user (2026-12-06)
- [x] Formats: MP3 320k, M4A AAC, AIFF, FLAC, WAV, Opus, WebM, with tips + dropdown menu in TUI
- [x] Full tags + DJ tags (BPM, key, Camelot, energy, danceability, valence, acousticness, liveness, speechiness), cover art
- [x] Rich CLI: progress bar, failure table, clean Ctrl+C with resume
- [x] Parallel downloads (`-j`, TUI `j`/`J`) with per-track progress %
- [x] Textual TUI (rekordbox-style): deck with cover (Kitty/Sixel terminals only) + DJ meters, multi-select browser (load several playlists), collection with background-highlight selection, download selected into per-playlist folders, pause/stop, copy/paste
- [x] Analyse: beat grid + sections → hot cues on Intro/Vocal/Chorus/Bridge/Outro, cached in `djacked-library.json` (CLI `djacked analyze [FOLDER]`, TUI `A` + cues column + deck CUES line)
- [x] Export for rekordbox + DJUCED (rekordbox.xml): beat grid, hot cues + memory cues, playlists (CLI `djacked analyze`, TUI `x`, in the footer)
- [x] README.md
- [x] SoundCloud fallback + chooser in the TUI when no sure match (title + length)
- [x] TUI tabs: Downloader / Analyzer (installed songs, A analyse, x export); copy-links removed
- [x] `--log [FILE]` debug log (status, warnings, tracebacks, yt-dlp output)
- [x] Cache (`~/.cache/djacked`): playlists + library list shown instantly then refreshed, ReccoBeats features cached per track; ✔ icon for already-downloaded tracks
- [x] Project structure: uv project, `src/djacked/` package (one module per component), docstrings, `docs/`
- [x] Settings popup (`=`): login/logout, default format, download folder, export folder (`~/.config/djacked/settings.json`, also CLI defaults)
- [x] UI/UX review + fixes (DESIGN.md): compact deck, ✔ column up front, confirm before whole-playlist download, per-tab header, cue legend, progress bar only when busy, window-fitted columns
- [x] Code review fixes (2026-12-06): kick-fitted beat grid on the attack (26/29 on the kick, was 9), key detection from audio, stricter upload matching (no karaoke/8D/other artist, Topic first), Analyzer `A` analyses missing / re-analyses when all done, `p` re-pick source, robust playlist parsing / session / cover, no mixed partial downloads, WebM from SoundCloud, duplicate names, `..` playlist names, XML control chars + real file length, clipboard hang, chooser left open after stop, pytest suite
- [x] Renamed to DJACKED (old config/cache/library migrated automatically), GitHub prep: LICENSE (MIT), .gitignore, pyproject metadata, easy README + `docs/user-guide.md` (2026-12-07)
- [x] GitHub Action: Linux AppImage + Windows .exe (PyInstaller, ffmpeg bundled), released on `v*` tags
- [x] CLI subcommands: `djacked analyze [FOLDER]` (analyse + rekordbox.xml), `djacked search QUERY [-d 1,3|all]`; `--analyse`/`--export` removed (2026-12-08)
- [x] Windows: native config/cache folders, Windows-safe file names, rekordbox Location, PowerShell clipboard + terminal paste, USB sticks via drive types (2026-12-08)
- [x] USB Manager `u`: drive/folder as default download + export folder (2026-12-08)
- [x] Review fixes (2026-12-08): CLI subcommands (`download/tui/login/logout/list/analyze/search`, old flags kept hidden), stdout = data / stderr = messages, `--json`, `--version`, examples in every `-h`, `analyze --no-tags`, real expired-login check; TUI: `q` asks while busy, `X` and `u` confirm, paste per tab, clipboard off the UI thread, toasts only for warnings
- [x] ~~Listening deck~~ removed (lag in tmux; DJ software does playback better)

## Next (verify / fix)
- [ ] First run of the build workflow (AppImage + Windows .exe): check both artifacts start, the TUI works in Windows Terminal, analysis (spawn) works on Windows, ctrl+c/ctrl+v, USB sticks listed with their label
- [x] Create the GitHub repo: done (github.com/aniko33/DJACKED); decide whether to publish fresh screenshots (current ones show personal playlists)
- [ ] Import `rekordbox.xml` in rekordbox and in DJUCED: tracks load, grid sits on the beat, hot cues land on phrase starts
- [ ] Check auto-cue quality on more genres (house, techno, hip-hop, live recordings)
- [ ] pytest: `fields()` and `tag()` per format (tests/test_core.py covers analysis, matching, parsing)

## Later (ideas)
- [ ] Vim motions / bindings (optional mode): `j`/`k` up/down, `gg`/`G` top/bottom (`g`/`G` exist), `ctrl+d`/`ctrl+u` half page, `/` search, `V` visual range select, counts (`5j`). Today `j`/`J` = parallel downloads, `h` = help, `l` = login: move those in vim mode
- [x] USB Manager tab: drives / any folder → playlists (folders, M3U) → songs with BPM, key, Camelot, cues
- [x] USB Manager: folder tree of playlists, `p` new M3U playlist from the selected songs; Analyzer: playlist side list filter (2026-12-08)
- [ ] USB Manager: copy selected songs / playlists to the stick, add songs to an existing M3U, read rekordbox `export.pdb` playlists
- [x] Better matching: YouTube Music "songs" search first (ISRC from ReccoBeats when known), then YouTube, SoundCloud (12/12 official audio on a chart sample)
- [x] Sort both tables by any column (`s` next column, `S` back to # order, or click a header)
- [x] Analyzer `X`: remove songs downloaded in several formats, pop-up picks the format to keep
- [x] Footer: only the main keys (stop/login only when they apply), `h` help lists every key; sort keys `s`/`S` next/previous, `[` ascending, `]` descending, `ctrl+s` original order
- [x] Selection: count on the table border, `esc` clears, `n` selects what's left to do, `c` selects Camelot-compatible tracks (harmonic mixing helper), messages say what an action runs on
- [x] Selection ranges: shift/drag range deselects when it starts on a selected row, range start shown on the border, mouse drag (works in tmux), home/end g/G, distinct cursor colour on selected rows
- [x] shift+arrow lag: 5x less terminal output and CPU per key (only changed rows repainted)
- [ ] Selection: `i` invert, keep selection across cache refresh / `X`
- [ ] Filter the collection ("not on disk", BPM range, key); text search
- [ ] Refit column widths on terminal resize; keep selection across cache refresh
- [ ] M3U playlist alongside the files; Serato / Traktor (NML) / Engine DJ export
- [ ] Download all playlists in the library in one go; "sync" mode that only fetches new tracks
- [x] Local estimate of all six DJ features in the analysis when ReccoBeats has no data (Analyzer, grey italic)
- [ ] Better local features (trained model, e.g. essentia), calibrate on more genres than house (valence/liveness/speechiness unverified on real music); show estimates in the Downloader and write them to tags
- [ ] Smarter auto cues: real vocal detection (source separation), drop/breakdown detection, loop markers on the intro/outro for mixing
- [x] Write cues into the file tags too (Serato Markers2: mp3/aiff/wav GEOB, flac, m4a) — not yet checked in Serato
- [ ] Open a cue-tagged file in Serato / Mixxx and check positions + colours
- [ ] Optional loudness normalization (ReplayGain tags)
- [ ] Theme setting
