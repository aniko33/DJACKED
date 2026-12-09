# DJACKED user guide

Everything DJACKED can do, step by step. New here? Start with the [Quick start in the README](../README.md#quick-start).

- [1. Install](#1-install)
- [2. Your first download](#2-your-first-download)
- [3. Log in (private playlists and Liked Songs)](#3-log-in-private-playlists-and-liked-songs)
- [4. Command line reference](#4-command-line-reference)
- [5. The interactive interface (TUI)](#5-the-interactive-interface-tui)
- [6. Choosing a format](#6-choosing-a-format)
- [7. Analyse: beat grid, key and hot cues](#7-analyse-beat-grid-key-and-hot-cues)
- [8. Export to rekordbox / DJUCED](#8-export-to-rekordbox--djuced)
- [9. How DJACKED finds the audio](#9-how-djacked-finds-the-audio)
- [10. Where files go](#10-where-files-go)
- [11. Troubleshooting](#11-troubleshooting)

---

## 1. Install

You need three things:

| What | Why | How to get it |
|------|-----|---------------|
| **uv** | installs Python and DJACKED's dependencies | `curl -LsSf https://astral.sh/uv/install.sh \| sh` ([other ways](https://docs.astral.sh/uv/getting-started/installation/)) |
| **ffmpeg** | converts the audio | Fedora `sudo dnf install ffmpeg` · Ubuntu/Debian `sudo apt install ffmpeg` · Arch `sudo pacman -S ffmpeg` · macOS `brew install ffmpeg` |
| **git** | to download the code | usually already installed |

Python 3.12+ is installed by uv automatically if you don't have it.

**Easiest — download a ready-made file** from the [Releases page](https://github.com/aniko33/DJACKED/releases): `DJACKED-x86_64.AppImage` (Linux) or `DJACKED.exe` (Windows, run it in Windows Terminal). Python, uv and ffmpeg are all included; use `./DJACKED-x86_64.AppImage …` or `DJACKED.exe …` wherever this guide says `djacked …`.

**Option A — install the `djacked` command** (recommended for users):

```sh
uv tool install git+https://github.com/aniko33/DJACKED
djacked --help
```

Update later with `uv tool upgrade djacked`.

**Option B — run from a cloned folder** (for tinkering):

```sh
git clone https://github.com/aniko33/DJACKED
cd DJACKED
uv sync
uv run djacked --help
```

With option B, put `uv run` in front of every command in this guide.

> Tested on Linux. macOS should work the same way (not tested yet).

## 2. Your first download

1. Open a playlist in Spotify (app or web) → **Share → Copy link to playlist**.
2. Paste it after `djacked`:

```sh
djacked https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M
```

You'll see a progress bar per track. When it's done, your files are in:

```
downloads/
└── Today's Top Hits/
    ├── Artist - Song.mp3
    └── ...
```

Each file is tagged with title, artist, album, cover art, **BPM, key, Camelot key** and **energy / danceability / valence / acousticness / liveness / speechiness**.

Run the same command again any time: finished tracks are skipped, interrupted ones are resumed. Press **Ctrl+C** to stop cleanly.

The playlist can be given as a URL, a `spotify:playlist:…` URI or just the ID (`37i9dQZF1DXcBWIGoYBM5M`).

## 3. Log in (private playlists and Liked Songs)

Public playlists work without an account. To get **your own private playlists** and **Liked Songs**, log in once. A **free** Spotify account is enough; DJACKED never asks for your password.

```sh
djacked login
```

1. Make sure you are logged in to <https://open.spotify.com> in your browser.
2. A page opens on your own computer (127.0.0.1). Click **"import my Spotify login"**: DJACKED picks up your Spotify login from Chromium, Chrome, Brave, Firefox, Edge, Vivaldi or Opera.
3. If that doesn't work, the page explains how to copy the `sp_dc` cookie by hand and paste it.

Then:

```sh
djacked list         # show your playlists
djacked liked         # download your Liked Songs
djacked logout       # forget the login
```

The login is stored in `~/.config/djacked/session.json`, readable only by you. Nothing is sent anywhere except Spotify.

## 4. Command line reference

```
djacked <command> [options]
djacked <playlist> [options]        (short for: djacked download <playlist>)
```

| Command | What it does |
|---------|--------------|
| `download PLAYLIST` | download a playlist URL / URI / ID, or `liked`, into `<out>/<playlist>/` |
| `sync [PLAYLIST…] [--liked] [--save]` | bring playlists up to date: only tracks not on disk yet are downloaded. No playlist given = the saved sync list (`--save` remembers the given ones), else **every playlist of your library**; `--liked` adds Liked Songs. Files of tracks removed from a playlist are counted, never deleted |
| `search QUERY [-n 10] [-d 1,3 \| all] [--json]` | search songs on Spotify (no login needed); `-d 1,3` downloads results 1 and 3, `-d all` all of them, into `<out>/Search/` |
| `analyze [FOLDER] [--no-tags] [--replaygain] [--windows E:] [--export LIST]` | analyse every song in the download folder (or one playlist folder in it): beat grid, key, hot cues, loops, loudness; then write `rekordbox.xml` and Traktor's `collection.nml` to the export folder and an `.m3u8` into every playlist folder. The hot cues are also written into the files (Serato markers) unless `--no-tags`; `--replaygain` also writes ReplayGain loudness tags; `--windows E:` (or `E:\Music`) writes the song paths for a Windows PC (see *Exporting for a Windows PC*); `--export rekordbox,traktor,m3u,serato,profile` (or `none`) picks what to write (default: the last choice in the TUI) |
| `import PROFILE [FOLDER] [--no-settings]` | take the analyses + settings of a DJACKED profile made on another computer (see *Using DJACKED on several computers*) |
| `tui [PLAYLIST]` | open the interactive interface |
| `login` / `logout` | Spotify account |
| `list [--json]` | list your playlists |

| Option | Commands | What it does | Default |
|--------|----------|--------------|---------|
| `-f, --format FMT` | download, sync, search, tui | `mp3`, `m4a`, `aiff`, `flac`, `wav`, `opus`, `webm` | `mp3` |
| `-o, --out FOLDER` | download, sync, search, tui | where to save files | `downloads` |
| `-j, --jobs N` | download, sync, search, tui | parallel downloads (1–8) | `3` |
| `--json` | search, list | results as JSON, for scripts | off |
| `--log [FILE]` | all | write a debug log | `~/.cache/djacked/djacked.log` |
| `--version` | — | print the version | — |

Defaults for `-f` and `-o` can be changed in the TUI settings (`=`); flags always win. `djacked <command> -h` shows examples for each command.

Results (tables, JSON) go to stdout; progress, messages and errors go to stderr. When stdout isn't a terminal (`djacked list | grep house`), tables become tab-separated lines. The old flags `--tui`, `--login`, `--logout`, `--list` still work.

### Examples

```sh
# Lossless AIFF for CDJs, into your music folder
djacked https://open.spotify.com/playlist/xxxx -f aiff -o ~/Music/DJ

# Liked Songs as M4A, 5 at a time
djacked liked -f m4a -j 5

# Analyse what you downloaded + write rekordbox.xml, ready to import
djacked analyze

# Only one playlist folder
djacked analyze downloads/"My Playlist"

# Every playlist of your library, only what's new (log in first)
djacked sync

# Keep two playlists up to date from now on
djacked sync https://open.spotify.com/playlist/aaaa https://open.spotify.com/playlist/bbbb --save
djacked sync          # later: just those two

# Search, then download results 1 and 2 as AIFF
djacked search fred again delilah -d 1,2 -f aiff

# Open the interface with a playlist already loaded
djacked tui https://open.spotify.com/playlist/xxxx

# Something went wrong? Keep a log
djacked tui --log
tail -f ~/.cache/djacked/djacked.log      # in another terminal
```

## 5. The interactive interface (TUI)

```sh
djacked tui
```

It has two tabs. Press **`1`** / **`2`** (or click them) to switch. The footer shows the main keys you can use right now (`D stop` only while downloading, `esc clear` only with a selection), the line above it tells you what just happened, and **`h`** lists every key.

### Tab 1: Downloader

Left: your playlists (when logged in). Right: the tracks of the loaded playlist, with BPM, key, Camelot, length and DJ features. Top: details of the track under the cursor (with cover art in terminals that support images, e.g. Kitty, WezTerm, foot).

Typical flow:

1. Press **`/`**, paste a playlist link, **Enter** — or pick one on the left and press **Enter**. Select several playlists with `space` to load them together.
2. Select tracks with **`space`** (or `shift+↑/↓` or a mouse drag for a range, **`a`** for all, **`n`** for everything not downloaded yet).
3. Press **`d`** to download. With nothing selected, it asks before downloading the whole playlist.

A **✔** next to a track means it's already on disk.

| Key | Action |
|-----|--------|
| `space` | select / unselect a track |
| `shift+↑` `shift+↓` | select a range; starting on a **selected** row it **deselects** instead (the top line says which, and from which row) |
| mouse drag | same as shift+arrows, works in tmux too (where shift+click doesn't) |
| `shift+pgup` `shift+pgdn` `shift+home` `shift+end` | range by a page / to the top or end |
| `home` `end` (or `g` `G`) | first / last row |
| `a` | select all / none |
| `i` | invert the selection |
| `esc` | clear the selection |
| `n` | select every track **not on disk** yet |
| `ctrl+f` | **filter**: words, `bpm:120-128`, `key:8A~`, `new`… (see below) |
| `c` | select tracks that **mix harmonically** with the one under the cursor (Camelot: same number, or ±1 with the same letter) |
| `d` | download selected (press again to pause / resume) |
| `D` | stop the download |
| `s` / `S` | sort by the next / previous column; or click any column header (again = reverse) |
| `[` / `]` | ascending ▲ / descending ▼ (every column starts ascending) |
| `ctrl+s` | back to `#` (playlist) order |
| `h` or `?` | help: every key, grouped |
| `f` / `F` | next / previous format |
| `j` / `J` (or `+` / `-`) | more / fewer parallel downloads |
| `/` | type or paste a playlist URL |
| `l` | log in |
| `=` | settings |
| `q` | quit (asks first while a download or analysis runs) |

To download **every playlist** at once: in the browser press `a` (select all), `enter` (load them together), then `d`; each goes into its own folder. From the command line, `djacked sync` does the same and only fetches what's new.

### Tab 2: Analyzer

Lists every song already downloaded to your output folder, so you can prepare them for your DJ software. The **playlists** list on the left shows **★ all songs** or one playlist only: move through it with `↑↓` (`tab` to get there). `A`, `x`, `n`, `c` and sorting then work on the songs shown.

| Key | Action |
|-----|--------|
| `space` / `shift+↑↓` / `a` | select songs |
| `esc` | clear the selection |
| `n` | select every song **not analysed** yet |
| `c` | select songs that **mix harmonically** with the one under the cursor |
| `A` | **analyse** songs not analysed yet; songs that already have an analysis (from an older djacked, or all of them when none is missing) are re-analysed only after you say yes in a pop-up |
| `x` | **export** `rekordbox.xml` + `collection.nml` + an `.m3u8` per playlist folder (analyses only songs with no analysis at all; existing analyses are exported as they are) |
| `p` | **re-pick the source** of the song under the cursor (when the wrong upload was downloaded) |
| `X` | **remove duplicates**: for songs on disk in more than one format, a pop-up asks which format to keep, then how many files will be deleted (songs without that format are left alone) |
| `s` `S` `[` `]` `ctrl+s` | sort: next / previous column, ascending, descending, back to `#` order (any header can be clicked too) |

`A` and `x` work on the selected songs, or on all of them when none are selected. The top line shows how many rows are selected (even when they're scrolled out of sight), and the status line always says what an action runs on ("3 selected" or "all 120 songs"). The **hot cues** column shows the sections found: **I**ntro, **V**ocal, **C**horus, **B**ridge, brea**K**down, **D**rop, **O**utro. The panel on top also shows the intro / outro loops, and the loudness (LUFS) when ReplayGain is on.

### Tab 3: USB Manager

Look at what's on a USB stick (or any folder) before a gig.

1. Plug the stick in. It shows up in **drives** (top left) with its free space; your download folder is listed there too. Not there? Press **`r`** to look again, or **`/`** and type any folder path (an SD card, another disk…).
2. **`enter`** on a drive opens it. The **playlists** tree shows:
   - **★ all songs** on it;
   - its **folders as a tree**, the way they are on the stick (most DJ sticks, and DJACKED's own downloads, use folders as playlists). A folder with only subfolders shows every song below it. `enter` folds / unfolds a folder;
   - every **M3U / M3U8** playlist (▤), inside the folder where the file is;
   - on a stick exported by rekordbox, **rekordbox's own playlists** (◆) under **◆ rekordbox**, in their folders and in rekordbox's order (read from `PIONEER/rekordbox/export.pdb`).
3. **`u`** makes the open drive (or the drive under the cursor in the drives list) your **default download and export folder** (it asks first, showing the old and new folders): new downloads and `rekordbox.xml` go straight onto the stick. Change it back in settings (`=`). If *windows paths* is set, the pop-up also shows where the songs will be on the Windows PC.
4. Move through the playlists with **`↑↓`**: the songs on the right show title, artist, folder, **BPM, key, Camelot, length, format** and **cues** (✔ = the file has hot cues in its tags, e.g. written by DJACKED's analysis).

5. **`p`** creates a **new playlist**: select songs (`space`, shift+arrows, `c` for harmonic matches…), press `p` and type a name. It's saved as `<name>.m3u8` in the open drive or folder, in the order shown, with paths relative to the playlist (so it still works when the stick gets another drive letter). Nothing selected = every song shown. rekordbox, Serato, VLC and most players open M3U8 files.

6. **`C`** **copies** the selected songs (nothing selected = every song shown, e.g. a whole playlist) to another drive or any folder. They land in the same folders as here (so `downloads/House/…` becomes `STICK/House/…`); songs already there with the same size are skipped; the free space is checked first; a song is only visible on the stick once it's completely copied. Analyses (grid, cues) come along in the stick's `djacked-library.json`, and copying an M3U or rekordbox playlist also writes `<playlist>.m3u8` on the stick (or adds to it).
7. **`m`** **adds** the selected (or shown) songs to an **existing M3U** on the drive: pick it from the list; songs already in it are skipped and the rest of the file is kept as it was.

Sorting (`s`, `[`, `]`, `ctrl+s`), selection, filter (`ctrl+f`) and `c` (harmonic matches) work like in the other tabs.

### Filter (`ctrl+f`, every tab)

Type one line; a row is shown when it matches **every** word:

| word | shows |
|------|-------|
| `daft punk` | title, artist, album or playlist containing both words |
| `bpm:124` · `bpm:120-128` | that BPM (124.0–124.99) / range |
| `key:8A,9A` · `key:Am` · `key:F#` | those keys (Camelot or musical) |
| `key:8A~` | keys that **mix** with 8A (7A 8A 9A 8B) |
| `new` | not on disk yet (Downloader) · not analysed (Analyzer) · no hot cues yet (USB) |
| `cues` · `nocues` | with / without hot cues |

The top line shows the filter and how many rows match. `d`, `A`, `x`, `C`… then work on what's shown (or on the selection). `ctrl+f` again changes it; an empty line shows everything. A typo like `bpm:fast` is explained in the box and not applied.

### Selection extras

`i` inverts the selection. Selections survive what used to clear them: a playlist refreshed from Spotify (the cached copy shows first), coming back to the Analyzer, `X` (the song stays selected in the format you kept), sorting, filtering and resizing the window (the columns refit to the new width).

### Vim keys (optional)

Settings → **keys** → *vim*: `j`/`k` down/up (with counts: `5j`), `gg`/`G` first/last row (`12G` = row 12), `ctrl+d`/`ctrl+u` half a page, `V` starts a visual range that follows `j`/`k` (`V` or `esc` ends it, the rows stay selected), `/` filter, `gt`/`gT` next/previous tab (digits are counts in vim mode). Their usual jobs move to `+`/`-` (parallel downloads), `?` (help) and `L` (log in), which also work in standard mode. In vim mode the footer and the help (`?`) show these keys instead of `h`/`l`/`j`/`1 2 3`, and `h`/`l`/`j`/digits never run their standard-mode action.

### Settings (`=`)

Log in / out, default format, download folder, export folder, **ReplayGain tags** (off by default), **Serato crates** (off by default), **windows paths** (see below), **theme** (`djacked`, `amber`, `ocean`, `contrast` for low-vision / bright rooms; shows after a restart) and **keys** (standard / vim). Saved in `~/.config/djacked/settings.json` (Windows: `%APPDATA%\djacked\settings.json`) and also used by the command line.

### Copy / paste

`Ctrl+V` pastes into the URL box (on Windows Terminal the terminal pastes itself; outside a text box, a Spotify link loads in the Downloader and a folder path opens in the USB Manager). `Ctrl+C` copies selected text in an input; otherwise it asks whether to quit (press it twice to quit).

## 6. Choosing a format

| Format | Pick it when… |
|--------|---------------|
| **mp3** (default) | you want it to play everywhere: CDJs, rekordbox, Serato, car stereo |
| **m4a** | you want smaller files and no re-encoding (YouTube's own AAC) |
| **aiff** | you play on CDJs / rekordbox and want lossless with proper tags |
| **flac** | you want lossless and smaller than AIFF (CDJ-2000NXS2 and newer, rekordbox) |
| **wav** | your gear is old; note many apps ignore WAV tags |
| **opus / webm** | you just want the original audio; **DJ software can't play these** |

The source is YouTube or SoundCloud audio, so lossless formats don't add quality: they only avoid further loss and make older gear happy.

## 7. Analyse: beat grid, key and hot cues

```sh
djacked analyze
```
or **`A`** in the Analyzer tab.

For each track DJACKED:

1. **Beat grid** — finds the tempo the kick drum follows and places the grid on the kick. It doesn't need Spotify's BPM (files from a USB stick or another source get the same grid). Hip-hop, breakbeats and DnB without a four-on-the-floor kick get a steady grid from the whole drum pattern; live recordings with real tempo changes follow the detected beats.
2. **Downbeat** — finds bar 1 from where the kick/bass is strongest and where the chords change.
3. **Key** — detects it from the audio when Spotify doesn't provide one.
4. **Sections** — splits the track into 4-bar phrases and labels them **Intro, Vocal, Chorus, Bridge, Breakdown** (the drums drop out), **Drop** (the beat comes back after a breakdown), **Outro**.
5. **DJ features** — estimates energy, danceability, etc. when the online database has none (shown in grey italic, also in the Downloader). They're written into the file tags too, marked `DJACKED_FEATURES=estimated`: they're rough guesses, mostly checked on house music.
6. **Hot cues** — one per section (A–H, coloured), plus a memory cue at the same spot for CDJs (in the export).
7. **Loops** — an 8-bar loop on the intro and on the outro, for mixing in and out (memory loops in rekordbox, loops in Traktor).
8. **Loudness** — with `--replaygain` (or the setting) the EBU R128 loudness (LUFS) and peak are measured, shown in the Analyzer and written as ReplayGain tags, which Mixxx, Serato's auto gain and most players can use. The audio itself is never changed. (Off by default: it makes the analysis ~30 % slower. Turning it on later only measures, it doesn't analyse again.)
9. **Cues in the file** — the hot cues are also written into the file's tags as **Serato markers** (mp3, aiff, wav, flac, m4a), so DJ software that reads Serato tags shows them without any import. Analysed before this existed? Press `A` in the Analyzer to analyse again.

It takes a few seconds per track, 3 at a time. Results are saved in `downloads/djacked-library.json`, so you never analyse the same file twice.

> **Treat cues as a first draft.** Sections are found by sound similarity, not AI: "Vocal" means "verse-like part", not "someone is singing". Check them by ear before a gig.

## 8. Export to rekordbox / DJUCED / Traktor / M3U

```sh
djacked analyze
```
(analyses what isn't analysed yet, then exports) or **`x`** in the Analyzer tab (analyses only songs with no analysis, never re-analyses). This writes `downloads/rekordbox.xml` (or into the export folder from settings) with every analysed track, its grid, hot cues and playlists (inside a **djacked** folder). Exports add up: each new playlist is added to the same file.

**rekordbox**

1. *Preferences → Advanced → Database → rekordbox xml* → choose `rekordbox.xml`.
2. In the browser's left panel open *rekordbox xml → djacked*.
3. Right-click a playlist → *Import Playlist*.

Tracks that are already in your rekordbox collection may keep their old grid and cues.

**DJUCED 6.3.2+**

Open `rekordbox.xml` from DJUCED's browser, right-click a playlist → *Import*.

**Traktor**

*File → Import Another Collection* → choose `collection.nml` (next to `rekordbox.xml`): tracks come with grid, hot cues, intro/outro loops, key and the playlists in a **djacked** folder. (Written from Traktor's own file format, not yet tested in Traktor itself: tell us how it goes.)

**Serato, VirtualDJ, Engine DJ, any player**

Every playlist folder gets `<playlist>.m3u8` (drag it into Serato's crates, open it in VirtualDJ or VLC). Serato also reads the hot cues and the intro / outro loops straight from the files.

**Choosing what to export**: `x` opens a list to tick: `rekordbox.xml`, `collection.nml` (Traktor), `.m3u8` per playlist folder, Serato crates, **DJACKED profile**. The choice is remembered (also the default of `djacked analyze`, which takes `--export rekordbox,profile`).

**Using DJACKED on several computers**: tick *DJACKED profile* (or `djacked analyze --export profile`): `djacked-profile.json` is written next to `rekordbox.xml` with every analysis (grid, cues, loops, key) and your settings. On the other computer copy the songs into its download folder (same playlist folders), then settings (`=`) › *djacked profile* › **import…**, or `djacked import djacked-profile.json`. Analyses are taken for songs that are there too and have none (or an older one); a song with the same name but another length (a different download) is skipped. Its settings are taken except the download / export folders (`--no-settings` keeps yours). Your Spotify login is never in the profile: log in again there.

**Exporting for a Windows PC**: rekordbox and Traktor need the full path of every song, so an export made on Linux / macOS points at this computer's folders. Set settings › *windows paths* (or `djacked analyze --windows …`):
- `E:` — the music is on a USB stick that Windows mounts as `E:`: each song keeps its place on the stick (`/run/media/me/STICK/House/x.mp3` → `E:\House\x.mp3`).
- `E:\Music` — the download folder will be `E:\Music` on the PC (copied there).

Empty = this computer's paths. The `.m3u8` playlists use relative paths and work anywhere.

**Serato crates** (optional): `djacked analyze --serato-crates`, or settings → *serato crates* → on (then `x` and `C` write them too). Each playlist becomes a crate inside a **djacked** crate, in the Serato library of the drive the music is on (`_Serato_` at the top of a USB stick) or in your home library (`Music/_Serato_`). Nothing is written where Serato keeps no library yet, and Serato's database and your other crates are never touched. **Close Serato first**: it saves its library when it quits. (Not yet tried in Serato itself: tell us how it goes.)

## 9. How DJACKED finds the audio

For each track it searches, in this order:

1. **YouTube Music by ISRC** (the code that identifies the exact recording), when one is known for the track;
2. **YouTube Music** by artist and title: its "songs" results are the official audio, not videos, lyric videos or covers;
3. **YouTube** (all videos);
4. **SoundCloud**.

It stops at the first **sure match**, which is a result where:

- its length is within 30 seconds of the Spotify track,
- its title contains the song name and the title or uploader contains the artist,
- it isn't a different version (karaoke, cover, nightcore, sped up, slowed, 8D, live, remix…) unless the Spotify title says so too.

On YouTube, official "Artist - Topic" uploads are preferred. On 12 chart songs, YouTube Music found the official audio every time, where plain YouTube often picked lyric videos from fan channels. It costs about 2–5 seconds per track.

When there is **no** sure match:

- **TUI**: a window lists the candidates (title, uploader, source, length difference). Pick one or press `Esc` to skip.
- **Command line**: the closest-length result is used if it's within 30 s; otherwise the track is listed as failed at the end. Open it in the TUI to choose by hand.

Got the wrong version? In the Analyzer tab put the cursor on the song and press **`p`** to pick another upload. The old file is kept until the new one is complete.

## 10. Where files go

| Path | What |
|------|------|
| `downloads/<playlist>/<artist> - <title>.<ext>` | your music (change with `-o` or settings) |
| `downloads/djacked-library.json` | analysis results |
| `downloads/rekordbox.xml` | the export |
| `~/.config/djacked/` (Windows: `%APPDATA%\djacked\`) | login (`session.json`) and settings |
| `~/.cache/djacked/` (Windows: `%LOCALAPPDATA%\djacked\cache\`) | cached playlists and DJ features (safe to delete) |

Upgrading from the old name *djacker*? Your login, settings, cache and `djacker-library.json` are moved over automatically the first time you run `djacked`.

## 11. Troubleshooting

| Problem | Fix |
|---------|-----|
| `ffmpeg not found` / conversion errors | install ffmpeg (see [Install](#1-install)) |
| "Not logged in" / "Invalid JSON" on private playlists | your Spotify login expired: `djacked login` (the error says so when it is) |
| Many downloads fail at once | YouTube may be rate-limiting you: lower `-j`, wait, update with `uv tool upgrade djacked` (yt-dlp changes often) |
| A track is missing in the CLI | no sure match was found: open `djacked tui` and pick a source |
| Wrong song or version downloaded | Analyzer tab → `p` |
| No cover art in the TUI | your terminal (or tmux) doesn't support images; the files still have covers |
| rekordbox / CDJ won't play the files | use `mp3`, `m4a`, `aiff` or `flac`, not `opus` / `webm` |
| Need details for a bug report | run with `--log` and attach `~/.cache/djacked/djacked.log` (it never contains your login) |
