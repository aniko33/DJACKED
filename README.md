# DJACKED

**Spend your time mixing, not preparing tracks.**

> **About this project**
> - 🤖 **Built with AI**: DJACKED is written with [Claude](https://claude.ai) (Anthropic's AI assistant).
> - 🎧 **Personal use only**: I made it for my own activities outside work, like making and mixing music. It is shared as-is, with no support or guarantees.
> - 🚧 **Still in development**: expect rough edges and changes. What's done and what's planned is in the [ROADMAP](ROADMAP.md).

DJACKED is a time-saver for DJs. Preparing a set usually means hours of busywork: hunting down every track, tagging it, finding its BPM and key, setting beat grids and cue points one by one. DJACKED does that for you, in one go:

- **Download**: paste a Spotify playlist link and get every track as a tagged audio file, in the format your gear plays. No Spotify Premium needed.
- **Analyse**: it finds the **BPM, key (Camelot)** and **energy**, fits the **beat grid** and places **hot cues** on the intro, chorus, bridge and outro.
- **Ready to play**: import everything into **rekordbox**, **DJUCED** or **Traktor** with a single file (or the M3U playlists anywhere else), then check and fill your USB stick before the gig.

What used to take an evening now runs while you make a coffee. Treat the auto cues as a first draft: a quick listen is still worth it before you play.

```sh
djacked https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M
```

```
downloads/
└── Today's Top Hits/
    ├── Artist - Song.mp3      ← title, artist, album, cover, BPM, key, Camelot, energy…
    └── ...
```

## See it in action

![Filter, harmonic matches and selection in the TUI](showcase/djacked_tui_tour.gif)

### Download a whole playlist in one command
![DJACKED downloading a playlist](showcase/djacked_download.gif)

<sub>Illustrative recording with example song names. Videos: [download](showcase/djacked_download.mp4) · [TUI tour](showcase/djacked_tui_tour.mp4)</sub>

### Analyse a folder: beat grid, key (Camelot), hot cues
![djacked analyze](showcase/cli_analyze.png)

### Search and download a single track
![djacked search](showcase/cli_search.png)

### Analyzer: beat grid, key, loudness, loops, hot cues (breakdown / drop)
![Analyzer](showcase/analyzer.png)

### Downloader
![Downloader](showcase/downloader.png)

### Filter any table: `bpm:120-128 key:8A~`
![Filter](showcase/filter.png)

### USB Manager: rekordbox playlists read from the stick
![USB Manager](showcase/usb_rekordbox.png)

| Settings (theme, vim keys, ReplayGain) | `contrast` theme |
|---|---|
| ![Settings](showcase/settings.png) | ![Contrast theme](showcase/theme_contrast.png) |

Press `h` in the TUI for every key (`?` with vim keys on), or run `djacked -h`:

| TUI help | CLI help |
|---|---|
| ![TUI help](showcase/help.png) | ![CLI help](showcase/cli_help.png) |

## Features

- 🎵 **Any playlist, any length** — public playlists without an account; your private playlists and **Liked Songs** with a free account
- 🏷️ **DJ tags** — BPM, key, Camelot, energy, danceability, valence… written into every file, with cover art
- 💾 **7 formats** — MP3 320k, M4A, AIFF, FLAC, WAV, Opus, WebM
- 🥁 **Analysis** — beat grid on the kick (with or without Spotify's BPM; hip-hop and DnB too), key detection, hot cues on Intro / Vocal / Chorus / Bridge / Breakdown / Drop / Outro, 8-bar loops on intro and outro, loudness (ReplayGain); cues also written into the file (Serato markers)
- 🎯 **Accurate matching** — official audio from YouTube Music first (by ISRC when known), then YouTube and SoundCloud
- 💽 **USB Manager** — browse the playlists and songs on a USB stick or any folder (rekordbox exports included), with BPM, key and cues; copy songs and playlists onto the stick, build and extend M3U playlists
- 🎛️ **Export** — `rekordbox.xml` (rekordbox, DJUCED) and `collection.nml` (Traktor) with grid, hot cues, loops and playlists, plus an `.m3u8` per playlist; optional ReplayGain tags
- 🔄 **Sync** — `djacked sync` keeps every playlist of your library (or the ones you pick) up to date, fetching only new tracks
- 🔎 **Filter** — `ctrl+f`: words, `bpm:120-128`, `key:8A~` (harmonic matches), `new`; optional vim keys and colour themes
- 🖥️ **Two ways to use it** — a one-line command, or a full-screen terminal interface
- ⏯️ **Resumable** — run it again and it continues where it stopped

## Download (no install)

Ready-to-run files are on the [Releases page](https://github.com/aniko33/DJACKED/releases) — ffmpeg is included:

- **Linux**: `DJACKED-x86_64.AppImage` → `chmod +x DJACKED-x86_64.AppImage && ./DJACKED-x86_64.AppImage` (no arguments = the interactive interface; add a playlist link to download from the command line)
- **Windows**: `DJACKED.exe` → run it from **Windows Terminal**: `.\DJACKED.exe tui`

Prefer installing from source? Follow the quick start below.

## Quick start

**1. Install the requirements** — [uv](https://docs.astral.sh/uv/) and [ffmpeg](https://ffmpeg.org/):

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh     # uv
sudo dnf install ffmpeg                             # Fedora  (Ubuntu: sudo apt install ffmpeg · macOS: brew install ffmpeg)
```

**2. Install DJACKED:**

```sh
uv tool install git+https://github.com/aniko33/DJACKED
```

**3. Download a playlist:**

```sh
djacked https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M
```

That's it. Your music is in the `downloads/` folder. 🎉

## Examples

```sh
# Choose a format (mp3, m4a, aiff, flac, wav, opus, webm)
djacked https://open.spotify.com/playlist/xxxx -f aiff

# Save somewhere else
djacked https://open.spotify.com/playlist/xxxx -o ~/Music/DJ

# Download faster (up to 8 at a time)
djacked https://open.spotify.com/playlist/xxxx -j 6

# Find a song and download result 1
djacked search daft punk one more time -d 1

# Get beat grids + hot cues and rekordbox.xml / collection.nml / .m3u8 to import
djacked analyze downloads

# Every playlist of your library, only the new tracks
djacked sync

# Your Liked Songs and private playlists (log in once, free account is fine)
djacked login
djacked list
djacked liked

# Open the interactive interface
djacked tui
```

## The interactive interface

```sh
djacked tui
```

Browse your playlists, pick tracks, download, analyse, export and check your USB stick — all from the keyboard. Three tabs: `1` Downloader, `2` Analyzer, `3` USB Manager.

| Tab 1: **Downloader** | | Tab 2: **Analyzer** | |
|---|---|---|---|
| `space` · `a` | select track · all | `space` · `a` | select song · all |
| `d` | download (again = pause) | `A` | analyse (grid, key, hot cues) |
| `D` | stop | `x` | export (never re-analyses): pick rekordbox.xml, Traktor .nml, .m3u8, Serato crates, DJACKED profile |
| `/` | paste a playlist link | `p` | pick a different source for a song |
| `f` | change format | `X` | remove duplicates (pick the format to keep) |
| `ctrl+f` | filter (`bpm:` `key:` `new`…) | `ctrl+f` | filter |

Tab 2 has a **playlists** list on the left: pick one to see (and analyse) only its songs.

Tab 3: **USB Manager** — pick a drive (`enter`) or type any folder (`/`); the left tree shows its folders and M3U playlists, `↑↓` shows their songs with BPM, key, Camelot and whether they carry hot cues. `u` (after a confirm) makes that drive/folder the default download + export folder. `p` makes a new M3U playlist on the stick from the selected songs, `m` adds them to an existing one, `C` copies them (with their analyses and playlist) to another drive. A stick exported by rekordbox shows its own playlists too (◆). `r` looks for drives again.

Every tab: `n` selects what's left to do (not downloaded / not analysed), `c` selects tracks that mix harmonically with the one under the cursor, `i` inverts the selection, `ctrl+f` filters, `esc` clears the selection, `s` / `S` sort by the next / previous column (or click any column header), `[` ascending, `]` descending, `ctrl+s` back to the original order, `=` settings (format, folders, ReplayGain, theme, vim keys), `q` quit (asks first while something runs).

Press **`h`** (**`?`** with vim keys on) for the full list of keys. The bottom bar shows only the main ones.

## Import into rekordbox, DJUCED, Traktor…

1. Run `djacked analyze` (or press `x` in the Analyzer tab).
2. **rekordbox:** *Preferences → Advanced → Database → rekordbox xml* → choose `downloads/rekordbox.xml`, then right-click a playlist under *rekordbox xml → djacked* → *Import Playlist*.
   **DJUCED 6.3.2+:** open `rekordbox.xml` in DJUCED's browser → right-click a playlist → *Import*.
   **Traktor:** *File → Import Another Collection* → `collection.nml` (next to `rekordbox.xml`; not yet tested in Traktor itself).
   **Serato, VirtualDJ, others:** each playlist folder has a `<playlist>.m3u8`; Serato also reads the hot cues and loops from the files, and with `djacked analyze --serato-crates` (or the setting) gets a **djacked** crate per playlist where it keeps a library (close Serato first).

> Auto hot cues are a smart first draft, not magic: check them by ear before your set.

## Documentation

- 📖 **[User guide](docs/user-guide.md)** — every option, the TUI, formats, analysis, export, troubleshooting
- 🛠️ [Developer docs](docs/README.md) — code layout, data files, how to test

## FAQ

**Do I need Spotify Premium?** No. A free account is only needed for private playlists and Liked Songs.

**Where does the audio come from?** Spotify gives the track list and metadata; the audio is found on YouTube Music (the official audio, by ISRC when known), then YouTube and SoundCloud, and matched by title, artist and length. When it isn't sure, the interface lets you choose.

**Is my password safe?** DJACKED never asks for it. `djacked login` copies your existing Spotify browser login, and stores it only on your computer.

**What leaves my computer?** Playlist and search requests go to Spotify, audio searches and downloads to YouTube / SoundCloud, and the Spotify track IDs of loaded tracks go to [ReccoBeats](https://reccobeats.com) (a free service) for the energy / danceability values and the ISRC used for matching. Nothing else: no account, no analytics.

**Which format should I pick?** `mp3` plays everywhere. For CDJs/rekordbox lossless, pick `aiff`. Avoid `opus`/`webm` for DJ software.

**It stopped halfway.** Run the same command again: finished tracks are skipped, the rest continue.

## Legal

DJACKED is for personal use. Downloading copyrighted music may be illegal where you live; only download music you have the right to. Not affiliated with Spotify, YouTube, SoundCloud, AlphaTheta (rekordbox) or Hercules (DJUCED).

## License

[MIT](LICENSE)
