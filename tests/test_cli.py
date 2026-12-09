"""Argument parsing of the djacked command (no network, nothing run)."""
import pytest

from djacked.cli import parse


def cmd(*argv):
    return parse(list(argv))[1]


def test_playlist_is_short_for_download():
    a = cmd("-f", "aiff", "https://open.spotify.com/playlist/x")
    assert (a.cmd, a.playlist, a.format) == ("download", "https://open.spotify.com/playlist/x", "aiff")


def test_old_flags_still_work():
    assert cmd("--tui").cmd == "tui" and cmd("--list").cmd == "list" and cmd("--login").cmd == "login"


def test_subcommands():
    a = cmd("search", "-d", "1,3", "daft", "punk")  # -d must not swallow the query
    assert (a.cmd, a.download, a.query) == ("search", "1,3", ["daft", "punk"])
    a = cmd("analyze", "music", "--no-tags")
    assert (a.cmd, a.folder, a.no_tags) == ("analyze", "music", True)
    assert cmd("list", "--json").json and cmd("tui", "liked").playlist == "liked"
    assert cmd().cmd is None  # no arguments: help


def test_download_needs_a_playlist():
    with pytest.raises(SystemExit):
        cmd("download")


def test_sync(tmp_path, monkeypatch):
    """Only new tracks are downloaded, a finished playlist is skipped, removed tracks are reported, not deleted."""
    import io
    import json
    from rich.console import Console
    from djacked import cli, util
    from djacked.tracks import track_base

    def track(i, pl):
        return {"id": f"t{i}", "name": f"Song {i}", "artists": ["A"], "album": "", "album_artist": "A", "date": "",
                "cover": None, "duration": 100.0, "track_number": None, "disc": None, "bpm": None, "key": "",
                "camelot": "", "camelot_color": None, "features": {}, "playlist": pl}
    playlists = {"p1": ("House", [track(1, "House"), track(2, "House")]), "p2": ("Done", [track(3, "Done")])}
    out = tmp_path / "dl"
    for t in [playlists["p1"][1][0], playlists["p2"][1][0], track(9, "House")]:  # 9: was removed from House
        f = track_base(out, t).with_suffix(".mp3")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    (out / "djacked-library.json").write_text(json.dumps({"House/A - Song 9.mp3": {"track": {}, "analysis": None}}))
    got = []

    def fake_download(tracks, out_root, fmt, jobs=1):
        for i, t in enumerate(tracks, 1):
            got.append(t["id"])
            yield i, t["name"], "start"
            yield i, t["name"], "ok"
    monkeypatch.setattr(cli, "load", lambda src, login=None: playlists[src])
    monkeypatch.setattr(cli, "add_features", lambda tracks: None)
    monkeypatch.setattr(cli, "download", fake_download)
    monkeypatch.setattr(util, "SETTINGS", tmp_path / "settings.json")
    console, data = Console(file=io.StringIO(), width=120), Console(file=io.StringIO(), width=120)
    cli.cli_sync(["p1", "p2"], out, "mp3", None, console, data, save=True)
    assert got == ["t2"]  # t1 and the whole of "Done" are on disk already
    table = data.file.getvalue()
    assert "House" in table and "Done" in table and "up to date" in console.file.getvalue()
    assert (out / "House" / "A - Song 9.mp3").exists()  # reported, never deleted
    assert cli.gone_files(out, "House", playlists["p1"][1]) == [out / "House" / "A - Song 9.mp3"]
    assert json.loads((tmp_path / "settings.json").read_text())["sync"] == ["p1", "p2"]
    got.clear()
    cli.cli_sync([], out, "mp3", None, console, data)  # no playlists given: the saved list
    assert got == ["t2"]  # the fake download wrote nothing, so t2 is still new


def test_sync_args():
    a = cmd("sync", "u1", "u2", "--liked", "-f", "flac")
    assert (a.cmd, a.playlists, a.liked, a.format) == ("sync", ["u1", "u2"], True, "flac")


def test_analyze_switches_can_be_turned_off(monkeypatch):
    from djacked import cli
    monkeypatch.setattr(cli, "settings", lambda: {"replaygain": True, "serato": True})
    a = cmd("analyze", "dl")
    assert a.replaygain and "serato" in a.export  # on from the settings
    a = cmd("analyze", "dl", "--no-replaygain", "--no-serato-crates")
    assert not a.replaygain and a.serato_crates is False  # main() drops serato from --export
    assert cmd("analyze", "--export", "rekordbox,profile").export == ["rekordbox", "profile"]
    assert cmd("analyze", "--export", "none").export == []
