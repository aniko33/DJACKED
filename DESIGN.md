# DJACKED: UI/UX design

How the terminal interface (`djacked --tui`) is organised, why it looks the way it does, and which design flaws were found and fixed. The code is in `src/djacked/tui/` (`app.py` layout, bindings and shared behaviour; `downloader.py`, `analyzer.py`, `usb_tab.py` one mixin per tab; `screens.py` pop-ups; `widgets.py` the selectable table; `theme.py` colours and cell renderers; `css/*.tcss` the styles).

Screenshots are in [docs/screenshots/](docs/screenshots/). They were taken with Textual's `run_test()` + `save_screenshot()` on the real cached playlists (downloads stubbed out), as described in `docs/development.md`.

## Who it is for, what they do

A DJ who wants Spotify playlists as tagged files and prepared cues, working in a terminal (often inside tmux, often without image support). The two jobs, in order:

1. **Downloader tab**: find a playlist, check what's in it (BPM, key, energy…), download all or part of it in a DJ format.
2. **Analyzer tab**: take what is on disk, detect the beat grid and sections, set hot cues, and export a `rekordbox.xml` for rekordbox or DJUCED.

Each tab answers one question: *"what do I want to get?"* and *"what do I have, and is it ready to play?"*

## Layout

```
 djacked · Liked Songs · 466 tracks · 27 on disk · 2 selected  ▸ downloading · d pause · D stop   ● logged in   ← head (per tab)
 1 Downloader   2 Analyzer                                                                       ← tabs (key = number)
┌ deck ───────────────────────────────────────────────────────────────────────────────────────┐
│ [cover]  Title  Artist                                                                       │  ← highlighted track
│          Album · year · ✔ on disk                                                            │
│          BPM 125  KEY Fm  CAMELOT 4A  TIME 6:14                                              │
│          energy ████████░░ 57   acousticness ░░░░ 1 …  (or one line: "no energy data")       │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
 › playlist url / id / liked   (enter = load)                       format MP3 320k ▾  ×3 parallel
┌ browser · 12 ─┐┌ collection · Liked Songs · ✔ 27/466 on disk ────────────────────────────────┐
│ Liked Songs   ││ #  ✔  title                    artist             bpm key cam time nrg dnc … │
│ Aniko_0x00…   ││ 1  ✔  Nel Nome Del Suono       Jestofunk          110 F   7B  6:36  95  74   │
│ …             ││ 3  ✔  Missing You - Rican…     Kim English        125 Fm  4A  6:14  57  80   │ ← selected = green row
└───────────────┘└──────────────────────────────────────────────────────────────────────────────┘
 [progress, only while busy]  status message (what happened / what to do next)
 space select  a all  d download  D stop  f format  j parallel  l login  = settings  / url  q quit   ← footer (only this tab's keys)
```

Analyzer tab:

```
┌ track ───────────────────────────────────────────────────────────────────────────────────────┐
│ GO!  GEE LEE  Aniko_0x00.asm/GEE LEE - GO!.mp3                                               │
│ GRID 127.0 BPM · constant grid   KEY -                                                       │
│ CUES A Intro 0:01  B Chorus 0:16  C Vocal 0:46 …                                             │
│ hot cue letters: I intro  V vocal  C chorus  B bridge  O outro                               │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
┌ installed songs in downloads · x exports to downloads/rekordbox.xml ─────────────────────────┐
│ #  title           artist        playlist        bpm key time fmt  hot cues                  │
│ 3  GO!             GEE LEE       Aniko_0x00.asm  127 -   3:01 mp3  ICVCVBVO                  │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Interaction model

- **Keyboard first, mouse works.** Every action has a key. Clicking a tab, a row or the format button does the same as its key.
- **Select, then act.** Lists behave like a file manager:
  - `space` toggles a row
  - `shift+↑↓` / `shift+PgUp/PgDn/Home/End` select a range
  - `a` selects all or none
  - `ctrl+click` toggles a row; `shift+click` selects a range, but Alacritty and tmux usually swallow shift+click, so the keyboard is the reliable path

  Actions (`d`, `A`, `x`) apply to the selection, or to everything when nothing is selected.
- **Big actions ask first.** `d` with nothing selected would download a whole playlist (hundreds of tracks). It opens a confirmation that says how many tracks are new and how many are already on disk.
- **Tabs own their keys.** The footer and the key handler only offer the active tab's actions (`check_action`). A stray `A` in the Downloader does nothing, and `d` in the Analyzer doesn't start a download.
- **Long work never blocks.** Loading, downloading and analysing run in workers. The UI stays usable, and the head shows what is running and how to pause or stop it.
- **Nothing is lost on interrupt.** Downloads are `.part` files until finished, and analysis results are saved as they come.
- **When the program isn't sure, it asks.** No confident YouTube or SoundCloud match opens a chooser (title, uploader, source, length difference) instead of guessing.

## Visual language

| element | meaning |
|---|---|
| accent green `#5fd7af` | focus (border of the active list), app name, primary button |
| blue row `#1d3b53` | cursor (highlighted row) |
| green row `#2d4a3e` | selected rows |
| `✔` green / `✘` red / `▸` yellow / `NN%` / `↷` / `■` | on disk / failed / starting / downloading / skipped / stopped |
| Camelot in Spotify's colour; grey italic + "est." | key from Spotify; key estimated by ReccoBeats (less reliable) |
| `-` | unknown value (never a fake 0) |
| section colours | Intro/Outro blue, Vocal teal, Chorus orange, Bridge purple: same in the cue list, the letters and the exported hot cues |
| dim grey | secondary text: hints, paths, units |
| pop-ups | rekordbox-preferences style: label column left, flat one-row controls (inputs, select, buttons without borders), focus = lighter background, primary button in accent |

There are two text channels, with separate jobs:
- **head**: the state of the current tab (what's loaded or installed, selection, running job, account)
- **status line**: the last thing that happened, or what to do next

Key hints live only in the footer.

## Review: flaws found and fixed (2026-12-06)

These were found from screenshots at 200×50 and 120×32 with real data. The before/after images are in `docs/screenshots/`.

| # | flaw | fix |
|---|---|---|
| 1 | The deck took 11 rows, mostly empty without a cover (most terminals in tmux show none). At 120×32 the collection showed only 9 tracks. | Compact deck (8 rows: title+artist on one line, album+on-disk, BPM/key line, meters). The collection now shows 13 rows at 120×32. |
| 2 | Tracks without DJ data showed six rows of `·········  -` meters. | One line instead: "no energy/danceability data for this track (ReccoBeats doesn't know it)". |
| 3 | The downloaded mark `✔` sat in an unlabeled last column, off-screen at 120 columns. | `✔` column right after `#`, header `✔`. The collection title shows "✔ 27/466 on disk", and the head and deck repeat it. |
| 4 | The status line repeated the footer's key hints ("space select · shift+↑↓ range · …"). | The status line only says what happened or what to do next. |
| 5 | An empty progress bar was always visible (with a red "indeterminate" animation at startup). | The bar only appears while a download or analysis runs. |
| 6 | A permanent "tip" line about the format used a row forever. | The tip appears in the status line when you change format (`f` or the ▾ menu, which also lists every tip). |
| 7 | `d` with nothing selected immediately downloaded the whole playlist (466 tracks). | Confirmation: "Download 439 new tracks of Liked Songs as MP3 320k? 27 already on disk are skipped". |
| 8 | The Analyzer's top line showed the Downloader's playlist and selection. | One top line per tab: the Analyzer shows installed / analysed / selected. |
| 9 | The hot cue letters (`ICVCVBCO`) had no legend. | A legend line in the Analyzer panel, coloured like the letters; the column is called "hot cues". |
| 10 | You only learned where `rekordbox.xml` goes after exporting. | The Analyzer table title says "x exports to downloads/rekordbox.xml". |
| 11 | Title/artist columns were fixed at 32/20 characters, cutting names on wide screens while half the table was empty. | Widths follow the window (60/40 split of the free space). |
| 12 | The footer was cut off at 120 columns. | Tab keys moved into the tab labels ("1 Downloader", "2 Analyzer") and labels shortened ("download", "format", "parallel"). |
| 13 | A stray horizontal scrollbar under the playlist browser. | `overflow-x: hidden` on the browser. |
| 14 | Long absolute paths in titles and messages were truncated. | Paths are shown relative to the current folder, or with `~`. |
| 15 | After a download, nothing pointed to the next step. | The finished message says "2 Analyzer to analyse them" and counts failures. |
| 16 | Settings and login pop-ups used 3-row bordered buttons, inputs and select: a 4-field form filled half the screen. | One row per setting, flat 1-row controls, save/cancel on one line at the bottom right. |

## Known limits / next ideas

- ~~Column widths are computed when a table is filled, not on resize.~~ Fixed (2026-12-08): a resize refills the tables (debounced 0.4 s), keeping selection and cursor.
- **Selection ranges** (2026-12-07): shift+arrows and mouse drag share one range logic. A range starting on a selected row deselects (mc / Total Commander style), so blocks can be removed without pressing space on every row. The top line shows "N selected · range|deselecting from #X"; the table border only says "esc clears selection" (a border change repaints the whole table, see MEMORY). The cursor on a selected row is bright teal + bold (cursor blue would hide the selection). home/end and g/G go to the first/last row (DataTable's own home/end scroll sideways).
- **Sorting**: every column sorts. `s` / `S` step to the next / previous column (always ascending first), `[` ascending, `]` descending, `ctrl+s` back to `#` order; clicking any header sorts by it, clicking again reverses. The sorted header shows ▲/▼, unknown values (`-`) always go last, `#` keeps the playlist position. Selection and cursor follow the tracks. Sorting is refused while a job runs (jobs address rows by position).
- **Filtering** (2026-12-08): `ctrl+f` opens one input line (words, `bpm:`, `key:` incl. harmonic `~`, `new`, `cues`); the head shows "filter “…” n/total" in the warning colour so a narrowed table is never mistaken for the whole playlist, and the download confirmation says "of the N shown". A malformed term is explained in the dialog instead of silently matching nothing.
- ~~Selection is lost when a cached playlist is refreshed.~~ Fixed (2026-12-08): kept by Spotify track id; the Analyzer keeps it by file (and by song name across `X`).
- **Themes** swap the default palette's colours in the CSS and the markup constants at start (restart to see a new one). Colours hard-coded in a few markup strings (white titles, red warnings) stay the same in every theme; `contrast` is meant for bright rooms and low vision (black panels, lighter dim text, stronger cursor/selection).
- **Vim keys** live in `SelTable.on_key`, which runs before the app's bindings, so `j`/`h`/`l` move instead of changing parallel downloads / opening help / login; `+`/`-`/`?`/`L` do those in both modes, and digits are counts, so tabs are `gt`/`gT` there.
- ~~Wrong matches can only be fixed by deleting the file.~~ Fixed: Analyzer `p` re-picks the source.
- **Cover art only shows with Kitty/Sixel graphics**; elsewhere the deck is text only (by design, no block-art fallback).
- **Colour is never the only signal** (✔/✘ symbols, letters for sections, words in the head), so the UI stays readable for colour-blind users and in 256-colour terminals.
