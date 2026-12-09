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


def test_export_keeps_old_analyses(tmp_path):
    """analyse_files(old=False), the export path: an analysis of an older VERSION is kept, not redone."""
    import json
    from djacked.library import analyse_files
    (tmp_path / "a.mp3").write_bytes(b"")
    t = {"name": "x", "artists": ["a"], "bpm": 0}
    (tmp_path / "djacked-library.json").write_text(json.dumps({"a.mp3": {"track": t, "analysis": {"version": 1}}}))
    totals = []
    analyse_files([("a.mp3", t)], tmp_path, lambda done, total, *_: totals.append(total), old=False)
    assert totals == [0]
