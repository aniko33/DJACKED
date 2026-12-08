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
| `search QUERY [-n 10] [-d 1,3 \| all] [--json]` | search songs on Spotify (no login needed); `-d 1,3` downloads results 1 and 3, `-d all` all of them, into `<out>/Search/` |
| `analyze [FOLDER] [--no-tags]` | analyse every song in the download folder (or one playlist folder in it): beat grid, key, hot cues, then write `rekordbox.xml` to the export folder. The hot cues are also written into the files (Serato markers) unless `--no-tags` |
| `tui [PLAYLIST]` | open the interactive interface |
| `login` / `logout` | Spotify account |
| `list [--json]` | list your playlists |

| Option | Commands | What it does | Default |
|--------|----------|--------------|---------|
| `-f, --format FMT` | download, search, tui | `mp3`, `m4a`, `aiff`, `flac`, `wav`, `opus`, `webm` | `mp3` |
| `-o, --out FOLDER` | download, search, tui | where to save files | `downloads` |
| `-j, --jobs N` | download, search, tui | parallel downloads (1–8) | `3` |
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
| `esc` | clear the selection |
| `n` | select every track **not on disk** yet |
| `c` | select tracks that **mix harmonically** with the one under the cursor (Camelot: same number, or ±1 with the same letter) |
| `d` | download selected (press again to pause / resume) |
| `D` | stop the download |
| `s` / `S` | sort by the next / previous column; or click any column header (again = reverse) |
| `[` / `]` | ascending ▲ / descending ▼ (every column starts ascending) |
| `ctrl+s` | back to `#` (playlist) order |
| `h` | help: every key, grouped |
| `f` / `F` | next / previous format |
| `j` / `J` | more / fewer parallel downloads |
| `/` | type or paste a playlist URL |
| `l` | log in |
| `=` | settings |
| `q` | quit (asks first while a download or analysis runs) |

### Tab 2: Analyzer

Lists every song already downloaded to your output folder, so you can prepare them for your DJ software. The **playlists** list on the left shows **★ all songs** or one playlist only: move through it with `↑↓` (`tab` to get there). `A`, `x`, `n`, `c` and sorting then work on the songs shown.

| Key | Action |
|-----|--------|
| `space` / `shift+↑↓` / `a` | select songs |
| `esc` | clear the selection |
| `n` | select every song **not analysed** yet |
| `c` | select songs that **mix harmonically** with the one under the cursor |
| `A` | **analyse** songs not analysed yet (if all are, re-analyse them) |
| `x` | **export** `rekordbox.xml` (analyses first if needed) |
| `p` | **re-pick the source** of the song under the cursor (when the wrong upload was downloaded) |
| `X` | **remove duplicates**: for songs on disk in more than one format, a pop-up asks which format to keep, then how many files will be deleted (songs without that format are left alone) |
| `s` `S` `[` `]` `ctrl+s` | sort: next / previous column, ascending, descending, back to `#` order (any header can be clicked too) |

`A` and `x` work on the selected songs, or on all of them when none are selected. The top line shows how many rows are selected (even when they're scrolled out of sight), and the status line always says what an action runs on ("3 selected" or "all 120 songs"). The **hot cues** column shows the sections found: **I**ntro, **V**ocal, **C**horus, **B**ridge, **O**utro.

### Tab 3: USB Manager

Look at what's on a USB stick (or any folder) before a gig.

1. Plug the stick in. It shows up in **drives** (top left) with its free space; your download folder is listed there too. Not there? Press **`r`** to look again, or **`/`** and type any folder path (an SD card, another disk…).
2. **`enter`** on a drive opens it. The **playlists** tree shows:
   - **★ all songs** on it;
   - its **folders as a tree**, the way they are on the stick (most DJ sticks, and DJACKED's own downloads, use folders as playlists). A folder with only subfolders shows every song below it. `enter` folds / unfolds a folder;
   - every **M3U / M3U8** playlist (▤), inside the folder where the file is.
3. **`u`** makes the open drive (or the drive under the cursor in the drives list) your **default download and export folder** (it asks first, showing the old and new folders): new downloads and `rekordbox.xml` go straight onto the stick. Change it back in settings (`=`).
4. Move through the playlists with **`↑↓`**: the songs on the right show title, artist, folder, **BPM, key, Camelot, length, format** and **cues** (✔ = the file has hot cues in its tags, e.g. written by DJACKED's analysis).

5. **`p`** creates a **new playlist**: select songs (`space`, shift+arrows, `c` for harmonic matches…), press `p` and type a name. It's saved as `<name>.m3u8` in the open drive or folder, in the order shown, with paths relative to the playlist (so it still works when the stick gets another drive letter). Nothing selected = every song shown. rekordbox, Serato, VLC and most players open M3U8 files.

Sorting (`s`, `[`, `]`, `ctrl+s`), selection and `c` (harmonic matches) work like in the other tabs.

> A stick exported by rekordbox keeps its playlists in a database (`PIONEER/rekordbox/export.pdb`) that DJACKED doesn't read yet; its music folders are still listed.

### Settings (`=`)

Log in / out, default format, download folder, export folder. Saved in `~/.config/djacked/settings.json` (Windows: `%APPDATA%\djacked\settings.json`) and also used by the command line.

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

1. **Beat grid** — finds the tempo the kick drum follows and places the grid on the kick. Tracks without a steady kick (breakbeat, garage, live drums) follow the detected beats.
2. **Downbeat** — finds bar 1.
3. **Key** — detects it from the audio when Spotify doesn't provide one.
4. **Sections** — splits the track into 4-bar phrases and labels them **Intro, Vocal, Chorus, Bridge, Outro**.
5. **DJ features** — estimates energy, danceability, etc. when the online database has none (shown in grey italic).
6. **Hot cues** — one per section (A–H, coloured), plus a memory cue at the same spot for CDJs (in the export).
7. **Cues in the file** — the hot cues are also written into the file's tags as **Serato markers** (mp3, aiff, wav, flac, m4a), so DJ software that reads Serato tags shows them without any import. Analysed before this existed? Press `A` in the Analyzer to analyse again.

It takes a few seconds per track, 3 at a time. Results are saved in `downloads/djacked-library.json`, so you never analyse the same file twice.

> **Treat cues as a first draft.** Sections are found by sound similarity, not AI: "Vocal" means "verse-like part", not "someone is singing". Check them by ear before a gig.

## 8. Export to rekordbox / DJUCED

```sh
djacked analyze
```
(analyses what isn't analysed yet, then exports) or **`x`** in the Analyzer tab. This writes `downloads/rekordbox.xml` (or into the export folder from settings) with every analysed track, its grid, hot cues and playlists (inside a **djacked** folder). Exports add up: each new playlist is added to the same file.

**rekordbox**

1. *Preferences → Advanced → Database → rekordbox xml* → choose `rekordbox.xml`.
2. In the browser's left panel open *rekordbox xml → djacked*.
3. Right-click a playlist → *Import Playlist*.

Tracks that are already in your rekordbox collection may keep their old grid and cues.

**DJUCED 6.3.2+**

Open `rekordbox.xml` from DJUCED's browser, right-click a playlist → *Import*.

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
