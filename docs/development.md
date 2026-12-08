# Development

```sh
uv sync                      # .venv from pyproject.toml + uv.lock
uv run djacked --help
uv run pyflakes src          # must stay clean
```

Needs `ffmpeg` on PATH. Python ≥3.12 (textual-image).

## Release builds

`.github/workflows/build.yml` builds a Linux AppImage and a Windows onefile `.exe` with PyInstaller (entry: `packaging/entry.py`, which calls `multiprocessing.freeze_support()` and puts the bundled ffmpeg first on PATH). Push a `v*` tag to build and attach them to a GitHub release, or run it by hand from the Actions tab. Local Linux build:

```sh
uv run --with pyinstaller pyinstaller --noconfirm --console --name djacked --paths src --onedir \
  --collect-all textual --collect-all spotapi --collect-submodules yt_dlp --collect-data librosa --collect-data textual_image \
  --add-binary "$(which ffmpeg):." packaging/entry.py
```

## Dependency gotchas

- `spotapi==1.2.8` is pinned: newer releases are async with different classes. It imports `pymongo`, `redis` and `websockets` without declaring them, so pyproject lists them.
- `librosa 1.0.1` segfaults in `beat_track`; it is excluded (`!=1.0.1`).
- Don't use the Spotify Web API (needs Premium) and don't reuse anonymous web tokens against it.

## Testing without real downloads

Test scripts run with `uv run python script.py` and need an `if __name__ == "__main__":` guard (analysis workers use forkserver, which re-imports the main module).

TUI: patch names in `djacked.tui.app` and drive it with Textual's pilot:

```python
import asyncio, djacked.tui.app as tapp, djacked.tui.downloader as tdl
tdl.load = lambda src, login=None: ("PL", [track_dict])  # patch names where they're used
tdl.add_features = lambda tracks: None
async def runner(app):
    async with app.run_test(size=(170, 40)) as pilot:
        await pilot.press("2")                  # Analyzer tab
        app.save_screenshot("shot.svg")
tapp.DjackedApp.run = lambda self, *a, **k: asyncio.run(runner(self))
tapp.run_tui("PL", "out", "opus", None, 1)
```

Other tips: point `djacked.util.CACHE` at a temp folder; a fake `download(todo, out, fmt, ctl, jobs, choose)` generator yielding `(pos, name, "ok")` exercises the download UI. Public test playlists: `37i9dQZF1DXcBWIGoYBM5M` (50 tracks), `37i9dQZF1DX4UtSsGT1Sbe` (150).

Agent-shell note: `cd` is aliased to a missing zoxide `z` there; use absolute paths.
