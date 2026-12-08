# Data and files

| file | written by | content |
|------|------------|---------|
| `~/.config/djacked/session.json` (mode 600; Windows: `%APPDATA%\djacked\`, cache in `%LOCALAPPDATA%\djacked\cache\`) | `spotify.save_login` | the `sp_dc` cookie. Never logged. |
| `~/.cache/djacked/features.json` | `features.add_features` | ReccoBeats features per Spotify track id |
| `~/.cache/djacked/playlist-<id>.json`, `library.json` | TUI | last loaded playlist / playlist list, shown instantly then refreshed |
| `~/.cache/djacked/djacked.log` | `logs.setup_log` | only with `--log` |
| `<out>/<playlist>/<artists - title>.<ext>` | `download` | tagged audio; `.part.<ext>` while unfinished |
| `<out>/djacked-library.json` | `library.update_library` | `{relative path: {"track": t, "analysis": a}}` |
| `<out>/rekordbox.xml` (or the export folder) | `rekordbox.write_rekordbox` | rekordbox/DJUCED import file |
| `<out>/collection.nml` (next to rekordbox.xml) | `export.write_nml` | Traktor collection: grid, hot cues, loops, key, playlists |
| `<out>/<playlist>/<playlist>.m3u8` | `export.write_m3us` | extended M3U per playlist folder, relative paths |
| `<drive>/_Serato_/Subcrates/djacked%%<playlist>.crate` (or `~/Music/_Serato_/…`) | `serato.write_crates` | opt-in Serato crate per playlist, drive-relative paths |
| `~/.config/djacked/settings.json` | TUI settings (`=`), `sync --save` | `format`, `out`, `export`, `replaygain` (bool), `serato` (bool: crates), `theme` (djacked/amber/ocean/contrast), `keys` (standard/vim), `sync` (playlist list) |

Tags djacked writes besides the usual ones: `CAMELOT`, `ENERGY`… (0-100), `SPOTIFY_URL`, `ISRC`; Serato `Markers2` hot cues (unless `--no-tags`); `REPLAYGAIN_TRACK_GAIN`/`_PEAK` (+ `R128_TRACK_GAIN` in Opus) only with `--replaygain` / the setting; for tracks ReccoBeats doesn't know, the local feature estimates plus `DJACKED_FEATURES=estimated`.

`update_library` takes a lock and replaces the file atomically, because download threads and the analysis write it at the same time.

## Track dict

Every layer passes the same plain dict (built by `spotify._track`, or by `library.track_from_file` for files found on disk):

```
id, name, artists[], album, album_artist, date, cover (url), duration (s),
track_number, disc, bpm, key, camelot, camelot_color, key_estimated,
features {energy, danceability, valence, acousticness, liveness, speechiness}, playlist
```

## Analysis dict

`analysis.analyse` returns `{"bpm": float or None, "tempo": [[first_downbeat_sec, bpm], …], "cues": [[sec, label], …], "loops": [[start_sec, end_sec, "Intro loop" | "Outro loop"], …], "duration": file seconds, "key": [pitch 0-11, mode 1=major/0=minor] or None, "features": {local estimates 0..1}, "loudness": {"lufs", "peak" (linear)} or None, "version": analysis.VERSION}` (an older `version` is re-analysed) (tempo = one marker per bar-1 position; one marker means a constant grid); labels are Intro / Vocal / Chorus / Bridge / Breakdown / Drop / Outro. See [analysis.md](analysis.md).

When `C` copies songs to a drive (USB Manager), their entries in `djacked-library.json` are copied into the drive's own `djacked-library.json`, so the stick keeps the analyses.
