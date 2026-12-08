# Data and files

| file | written by | content |
|------|------------|---------|
| `~/.config/djacked/session.json` (mode 600; Windows: `%APPDATA%\djacked\`, cache in `%LOCALAPPDATA%\djacked\cache\`) | `spotify.save_login` | the `sp_dc` cookie. Never logged. |
| `~/.cache/djacked/features.json` | `features.add_features` | ReccoBeats features per Spotify track id |
| `~/.cache/djacked/playlist-<id>.json`, `library.json` | TUI | last loaded playlist / playlist list, shown instantly then refreshed |
| `~/.cache/djacked/djacked.log` | `logs.setup_log` | only with `--log` |
| `<out>/<playlist>/<artists - title>.<ext>` | `download` | tagged audio; `.part.<ext>` while unfinished |
| `<out>/djacked-library.json` | `library.update_library` | `{relative path: {"track": t, "analysis": a}}` |
| `<out>/rekordbox.xml` | `rekordbox.write_rekordbox` | rekordbox/DJUCED import file |

`update_library` takes a lock and replaces the file atomically, because download threads and the analysis write it at the same time.

## Track dict

Every layer passes the same plain dict (built by `spotify._track`, or by `library.track_from_file` for files found on disk):

```
id, name, artists[], album, album_artist, date, cover (url), duration (s),
track_number, disc, bpm, key, camelot, camelot_color, key_estimated,
features {energy, danceability, valence, acousticness, liveness, speechiness}, playlist
```

## Analysis dict

`analysis.analyse` returns `{"bpm": float or None, "tempo": [[first_downbeat_sec, bpm], …], "cues": [[sec, label], …], "duration": file seconds, "key": [pitch 0-11, mode 1=major/0=minor] or None, "version": analysis.VERSION}` (an older `version` is re-analysed) (tempo = one marker per bar-1 position; one marker means a constant grid); labels are Intro / Vocal / Chorus / Bridge / Outro. See [analysis.md](analysis.md).
