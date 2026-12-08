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
