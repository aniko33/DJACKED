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
- [x] Roadmap pass (2026-12-08, evening; synthetic genre bench `tests/bench_genres.py`, 65+ tests):
  - Grid without Spotify's BPM (local files, USB): guess-free tempo scan as a rescue (a 126 BPM track was 123 BPM in 3 pieces); constant grids for hip-hop / breakbeat / DnB from the onset envelope; tempo fine-tuning no longer clamped at ±2 %. Bench: 17/18 tempos (was 12/18)
  - Downbeat from kick + harmonic change: hot cues on bar 1 on 17/18 bench tracks (was 5/18, mostly 2 beats off)
  - Breakdown / Drop sections (K / D), 8-bar intro / outro loops (rekordbox memory loops, Traktor loops), EBU R128 loudness
  - Export: Traktor `collection.nml`, `.m3u8` in every playlist folder, optional ReplayGain tags (`--replaygain`, setting)
  - Local feature estimates shown in the Downloader and written to tags as `DJACKED_FEATURES=estimated`
  - pytest: `fields()` / `tag()` for all 7 formats, Serato Markers2 round trip against an independent reader
  - TUI: `ctrl+f` filter (words, `bpm:`, `key:` incl. harmonic `~`, `new`, `cues`), `i` invert, selection kept across cache refresh / Analyzer refresh / `X` / resize, columns refit on resize, themes (djacked, amber, ocean, contrast), optional vim keys, settings for ReplayGain / theme / keys
  - USB Manager: rekordbox `export.pdb` playlists (dependency-free reader; row counts checked on a real 3886-track export from rekordcrate's test data), `C` copy songs / playlists to a drive (analyses and playlist come along), `m` add to an existing M3U
  - `djacked sync`: every playlist of the library (or a saved list), only new tracks, removed tracks reported never deleted
  - Docs: ReccoBeats in the FAQ (what leaves the computer), `.python-version` = oldest supported Python (3.12, like the builds)
- [x] Create the GitHub repo: done (github.com/aniko33/DJACKED); decide whether to publish fresh screenshots (current ones show personal playlists)
- [x] 3/4 music: conservative meter detection from harmonic rhythm, bars of 3 for cues / loops, `Metro="3/4"` in rekordbox.xml (2026-12-08 night; checked on one real waltz, all 4/4 tracks unchanged). More real 3/4 and 6/8 examples would help tune it
- [x] ~~pytest: `fields()` and `tag()` per format~~ (tests/test_tags.py)
- [x] 0.2.2 (2026-12-09): roadmap pass merged (see above), review fixes (export folder setting, tempo without candidates, quit stops ReplayGain, filter kept on settings change, Serato crate names, Traktor grid BPM), `x` export never re-analyses (only songs with no analysis), `A` asks before re-analysing, vim mode: footer / help show `?` `L` `+` `-` `gt`, `h`/`l`/`j`/digits never run their standard action, `gt` on empty tables; tests use their own settings file

- [x] 0.2.3 (2026-12-09): export picker on `x` / `analyze --export` (rekordbox.xml, Traktor NML, M3U8, Serato crates, DJACKED profile), DJACKED profile = analyses + settings to carry to another computer (`djacked import`, settings › import), *windows paths* setting / `--windows` for exports used on a Windows PC, USB folder names with `/` on Windows (failing test on the Windows CI)

## ROADMAP to 0.2.4 — verify and fix (real software, hardware, platforms)
Things the test suite can't prove: each needs the real program, device or account. Tick them once tried by hand.

**CI and builds**
- [x] First run of the tests workflow (`tests.yml`): Linux and macOS green; Windows had 1 failure (`usb.scan` folder names with `\`), fixed in 0.2.3, all three green on the 0.2.3 commit
- [ ] First run of the build workflow (AppImage + Windows .exe): check both artifacts start, the TUI works in Windows Terminal, analysis (spawn) works on Windows, ctrl+c/ctrl+v, USB sticks listed with their label. Linux PyInstaller onedir with the workflow's flags built and smoke-tested locally on 2026-12-08 (CSS bundled for the themes, `analyze` with worker processes and the bundled ffmpeg, TUI driven in a pseudo-terminal: tabs, filter, quit)
- [ ] AppImage and Windows `.exe` from the build workflow start, TUI works (Windows Terminal), analysis with `spawn` on Windows, ctrl+c / ctrl+v, paste of a link

**DJ software**
- [ ] rekordbox: import `rekordbox.xml` → tracks load, grid sits on the beat, hot cues on phrase starts, memory loops on intro / outro, `Metro="3/4"` on waltzes
- [ ] DJACKED profile across two real computers (Linux → Windows): export with `x`, copy songs, import, Analyzer shows the analyses, export there
- [ ] Export made on Linux with *windows paths* (`E:` for a stick, or `E:\Music`) imported in rekordbox / Traktor on Windows: songs found without Relocate
- [ ] DJUCED (6.3.2+): import the same `rekordbox.xml` → tracks, grid, cues
- [ ] Traktor: import `collection.nml` → locations resolve (Windows drive letter, macOS volume), grid, hot cues, loops, key, playlists
- [ ] Serato: open a cue-tagged file (mp3, aiff, wav, flac, m4a) → cue positions, colours, names, saved intro / outro loops
- [ ] Serato crates (`--serato-crates`): crates show up, including tracks Serato hasn't added to its database yet
- [ ] Mixxx: same cue-tagged files → cues read
- [ ] Engine DJ: import of the Serato library / M3U8 brings cues and playlists along
- [ ] ReplayGain tags (`--replaygain`): the DJ software / player levels tracks as expected

**Hardware**
- [ ] USB copy (`C`) to a real stick on Linux, Windows, macOS: drive list with labels, free-space check, FAT32 / exFAT names
- [ ] A CDJ / standalone player reads the copied folders and the M3U8 playlists
- [ ] USB Manager reads `export.pdb` playlists from a stick exported by the user's own rekordbox

**Accounts, downloads, TUI**
- [ ] `djacked sync` on the real library over a few days: only new tracks, removed ones reported
- [ ] Interactive `djacked login` prompt typed by a human; expired-login message after the `sp_dc` cookie expires
- [ ] Very long pause of a download (YouTube may drop the connection)
- [ ] Download matching on a large real playlist: share of official audio vs wrong versions
- [ ] Vim keys by hand in a real terminal (tmux too): footer shows `?` / `L`, `gt`/`gT` on every tab, counts
- [ ] Re-analysis pop-up and export without re-analysis on the real library (old VERSION 4 analyses)
- [ ] pytest for two review fixes without a test yet: quitting during the ReplayGain pass, changing the download folder with a filter on

## ROADMAP to 0.3.0 — analysis on real music
(by ear, against the DJ software's own grid; the synthetic bench `tests/bench_genres.py` only catches regressions)

- [ ] Check auto-cue quality on **real** music of more genres: the synthetic bench (`tests/bench_genres.py`) now covers house, techno, deep house, hip-hop with swing, pop, DnB and an arranged house track with breakdown / drop; re-check the 29 real house tracks of the 2026-12-06 review (grid within 35 ms on 26) after the downbeat change, and live recordings
- [ ] Grid and downbeat on real house / techno (re-check the 29 tracks of 2026-12-06 after the downbeat change)
- [ ] Hip-hop, DnB, breakbeat, garage, live recordings: constant vs dynamic grid, tempo without Spotify's BPM (local files)
- [ ] DnB without Spotify's BPM still gets 130.5 (¾ of 174): the first grid path accepts it at 30 % kick-on-beat. Measured, not applied: the share of the full onset energy on that grid's beats is 0.21 for the synthetic DnB, but only 0.33 / 0.37 on real steady tracks (pop, ragtime) and ≥0.51 on the rest, so a "prefer the onset tempo below 0.25-0.35" rule has too thin a margin without real DnB and house to check it on (downloads from Spotify carry the BPM and are fine)
- [ ] 3/4 and 6/8 tracks: meter detection, bars of 3
- [ ] Section labels and Breakdown / Drop cues land where a DJ would put them
- [ ] Section boundaries can land a phrase off when parts differ mostly in the drums (QA 2026-12-08): the same synthetic track gave the outro at bar 32 as MP3 / M4A, bar 36 as WAV / FLAC / AIFF, and no intro / outro as Opus / WebM (the raw timbre + harmony boundary sat at bar 33 vs 35, and the 4-bar snap rounded them apart). Tried: move a boundary to the phrase within ±8 bars with the strongest 4-bar change in kick drive + loudness when 2x stronger. It fixed all 7 formats and kept the bench, but changed the sections of 4 of the 7 real recordings (ragtime, waltz, two classical pieces: low piano / string notes count as "kick" below 150 Hz), unverifiably, so it wasn't applied. Needs real dance tracks with annotated phrase starts (e.g. Harmonix Set annotations + the audio) to tune it, or to limit it to tracks whose kick is four-on-the-floor
- [ ] Key detection on house / techno (only checked on pop so far)
- [ ] Local feature estimates (energy, danceability, valence, liveness, speechiness) look sensible outside house
- [ ] Engine DJ database export: no Python reader exists to check one against (libdjinterop is C++), the SQLite schema changes between Engine versions and it would mean writing into the user's Engine library. Engine DJ imports Serato libraries (now with crates, cues and loops) and M3U meanwhile
- [ ] Better local features (trained model, e.g. essentia), calibrate on more genres than house (valence/liveness/speechiness unverified on real music): needs a labelled set of real tracks
- [ ] Real vocal detection (source separation, e.g. a small ML model): "Vocal" still means "verse-like part". Not even a non-ML feasibility check was possible on 2026-12-08: the reachable CC test audio (librosa's examples) has one sung track. Needs annotated data first, e.g. the Jamendo vocal detection corpus (sung / not sung per segment) or MUSDB18 (separate vocal stems give the ground truth), then a check that a cheap detector (REPET-SIM foreground energy in the voice band, or a small pretrained model) beats "loudest repeating part" on DJ music

## Later (ideas)
- [x] Vim keys (settings › keys): `j`/`k`, counts, `gg`/`G`, `ctrl+d`/`ctrl+u`, `V` visual range, `/` filter, `gt`/`gT` tabs; `+`/`-`, `?`, `L` for parallel / help / login (2026-12-08)
- [x] USB Manager tab: drives / any folder → playlists (folders, M3U) → songs with BPM, key, Camelot, cues
- [x] USB Manager: folder tree of playlists, `p` new M3U playlist from the selected songs; Analyzer: playlist side list filter (2026-12-08)
- [x] USB Manager: copy selected songs / playlists to the stick (`C`), add songs to an existing M3U (`m`), read rekordbox `export.pdb` playlists (◆) (2026-12-08)
- [x] Better matching: YouTube Music "songs" search first (ISRC from ReccoBeats when known), then YouTube, SoundCloud (12/12 official audio on a chart sample)
- [x] Sort both tables by any column (`s` next column, `S` back to # order, or click a header)
- [x] Analyzer `X`: remove songs downloaded in several formats, pop-up picks the format to keep
- [x] Footer: only the main keys (stop/login only when they apply), `h` help lists every key; sort keys `s`/`S` next/previous, `[` ascending, `]` descending, `ctrl+s` original order
- [x] Selection: count on the table border, `esc` clears, `n` selects what's left to do, `c` selects Camelot-compatible tracks (harmonic mixing helper), messages say what an action runs on
- [x] Selection ranges: shift/drag range deselects when it starts on a selected row, range start shown on the border, mouse drag (works in tmux), home/end g/G, distinct cursor colour on selected rows
- [x] shift+arrow lag: 5x less terminal output and CPU per key (only changed rows repainted)
- [x] Selection: `i` invert, keep selection across cache refresh / `X` (2026-12-08)
- [x] Filter every table (`ctrl+f`): text, BPM range, key / harmonic keys, not on disk / not analysed, cues (2026-12-08)
- [x] Refit column widths on terminal resize; keep selection across cache refresh (2026-12-08)
- [x] M3U playlist alongside the files, Traktor (NML) export (2026-12-08)
- [x] Serato crates (opt-in: `analyze --serato-crates`, setting, `C` copies): `djacked%%<playlist>.crate` in the `_Serato_` library of the drive the files are on (or `~/Music/_Serato_`), paths drive-relative as serato-tools documents them; only where a `_Serato_` folder exists, Serato's database and other crates untouched; read back by serato-tools in the tests (2026-12-08 night). Hot cues now also carry the intro / outro loops as Serato saved loops
- [x] Download all playlists in one go (TUI: `a` + `enter` + `d` in the browser) and `djacked sync` that only fetches new tracks (2026-12-08)
- [x] Local estimate of all six DJ features in the analysis when ReccoBeats has no data (Analyzer, grey italic)
- [x] Show local feature estimates in the Downloader and write them to tags, marked `DJACKED_FEATURES=estimated` (2026-12-08)
- [x] Smarter auto cues: breakdown / drop detection, 8-bar loops on the intro / outro, harmony-aware downbeat (2026-12-08)
- [x] Write cues into the file tags too (Serato Markers2: mp3/aiff/wav GEOB, flac, m4a) — not yet checked in Serato
- [x] Optional loudness normalization: ReplayGain tags from EBU R128 (`--replaygain`, setting) (2026-12-08)
- [x] Theme setting: djacked, amber, ocean, contrast (2026-12-08)
