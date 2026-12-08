"""library.installed(): songs at any depth (USB sticks keep them at the top), djacked's own folders too."""
from djacked.library import folder, installed


def test_installed_any_depth(tmp_path):
    for f in ("top.FLAC", "House/a - b.mp3", "Genres/Deep/c.flac", "House/x.part.mp3", ".hidden/d.mp3",
              "PIONEER/e.mp3", "notes.txt"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"")
    keys = [k for k, *_ in installed(tmp_path)]
    assert keys == ["Genres/Deep/c.flac", "House/a - b.mp3", "top.FLAC"]
    assert [folder(k) for k in keys] == ["Genres/Deep", "House", ""]
