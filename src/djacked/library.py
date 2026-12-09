"""djacked-library.json in the output folder: every downloaded file, its Spotify metadata and its analysis.

Download threads and the analysis both write it, so every write goes through update_library() (lock + atomic)."""
import json
import multiprocessing
import os
import sys
import threading
from concurrent.futures import ProcessPoolExecutor, FIRST_COMPLETED, wait
from pathlib import Path

import mutagen

from .analysis import VERSION, analyse, loudness, quiet_worker
from .config import FORMATS, LIBRARY
from .logs import log
from .tags import write_cues, write_estimated_features, write_replaygain
from .tracks import track_label


LIB_LOCK = threading.Lock()  # downloads (worker threads) and analysis both update djacked-library.json


def library(out_root):
    """djacked-library.json: {file path relative to out: {"track": ..., "analysis": ... or None}}."""
    path = Path(out_root) / LIBRARY
    old = path.with_name("djacker-library.json")  # renamed from djacker: keep old analyses
    if old.exists() and not path.exists():
        old.rename(path)
    return json.loads(path.read_text()) if path.exists() else {}


def update_library(out_root, change):
    """Read-modify-write djacked-library.json under a lock; drops entries whose file is gone. Returns the library."""
    out_root = Path(out_root)
    with LIB_LOCK:
        lib = library(out_root)
        change(lib)
        lib = {k: v for k, v in lib.items() if (out_root / k).exists()}
        tmp = out_root / f"{LIBRARY}.tmp"
        tmp.write_text(json.dumps(lib, indent=1, ensure_ascii=False))
        tmp.replace(out_root / LIBRARY)
    return lib


def remember(out_root, f, t):
    """A finished download: record its Spotify metadata (the Analyzer lists it); a new file needs a new analysis."""
    update_library(out_root, lambda lib: lib.__setitem__(Path(f).relative_to(Path(out_root)).as_posix(),
                                                         {"track": t, "analysis": None}))


def track_from_file(f):
    """Minimal track dict from a file's tags, for files downloaded before the library recorded them."""
    artists, _, name = f.stem.partition(" - ")
    t = {"id": "", "name": name or artists, "artists": [artists] if name else [], "album": "", "album_artist": "",
         "date": "", "cover": None, "duration": 0.0, "track_number": None, "disc": None, "bpm": None, "key": "",
         "camelot": "", "camelot_color": None, "features": {}, "playlist": f.parent.name}
    try:
        m = mutagen.File(f, easy=True)
        t["duration"] = float(m.info.length)
        tags = m.tags or {}
        first = lambda k: (tags.get(k) or [""])[0]  # noqa: E731
        t["name"], t["album"], t["date"] = first("title") or t["name"], first("album"), first("date")[:10]
        t["artists"] = list(tags.get("artist") or t["artists"])
        t["bpm"] = float(first("bpm")) if first("bpm") else None
    except Exception:  # untaggable (webm) or odd tags: the file name is enough
        pass
    return t


def installed(out_root):
    """Every finished song under out_root, at any depth (djacked's <playlist>/ folders, but also songs at the top
    of a USB stick or in Artist/Album trees): [(key, track, analysis or None)], sorted by path."""
    from .usb import MAX_DEPTH, SKIP  # usb imports this module
    out_root = Path(out_root)
    lib = library(out_root)
    found = []
    for dirpath, dirnames, filenames in os.walk(out_root):
        here = Path(dirpath)
        depth = len(here.relative_to(out_root).parts)
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP and depth < MAX_DEPTH]
        for name in filenames:
            f = here / name
            if f.suffix[1:].lower() in FORMATS and ".part" not in f.suffixes and not name.startswith("."):
                key = f.relative_to(out_root).as_posix()
                e = lib.get(key) or {}
                found.append((key, e.get("track") or track_from_file(f), e.get("analysis")))
    return sorted(found, key=lambda e: e[0])


def folder(key):
    """The playlist folder of a library key ('House/x.mp3' -> 'House', 'x.mp3' -> '' = the top folder)."""
    return key.rpartition("/")[0]


def duplicates(keys):
    """Same song in several formats: {"<playlist>/<name>": [file keys]} for names with 2+ files."""
    groups = {}
    for k in keys:
        groups.setdefault(k.rsplit(".", 1)[0], []).append(k)
    return {name: ks for name, ks in groups.items() if len(ks) > 1}


def remove_duplicates(out_root, keys, fmt):
    """Delete the other formats of every song that has a fmt file; songs without one are left alone.
    Returns the deleted keys."""
    out_root = Path(out_root)
    gone = [k for ks in duplicates(keys).values() if any(k.endswith("." + fmt) for k in ks)
            for k in ks if not k.endswith("." + fmt)]
    for k in gone:
        (out_root / k).unlink(missing_ok=True)
    update_library(out_root, lambda lib: None)  # drops the deleted files' entries
    return gone


def analyse_files(entries, out_root, progress=None, force=False, tags=True, replaygain=False, stop=None, old=True):
    """Analyse [(key, track)] files (beat grid + hot cues on Intro/Vocal/Chorus/Bridge/Outro) that aren't analysed
    yet and save them in djacked-library.json. progress(done, total, label, error) is called once at the start
    (done=0, label=None: the total is known) and after each one.
    force=True analyses them again even if done; tags=False doesn't write cues into the files; replaygain=True also
    writes ReplayGain tags (the audio isn't changed); old=False keeps analyses of an older VERSION (export: only
    what has none is analysed). Returns (library, failed labels)."""
    out_root = Path(out_root)
    lib = library(out_root)
    def needed(a):
        return force or not a or old and a.get("version") != VERSION
    todo = [(k, t) for k, t in entries if needed((lib.get(k) or {}).get("analysis"))]
    done, failed = {}, []
    # separate processes: librosa holds the GIL, and analysis is CPU-bound (a few seconds per track)
    ex = ProcessPoolExecutor(max(1, min(3, (os.cpu_count() or 2) // 2)), mp_context=multiprocessing.get_context("spawn" if sys.platform == "win32" else "forkserver"), initializer=quiet_worker)
    try:
        if progress:
            progress(0, len(todo), None, None)
        futures = {ex.submit(analyse, out_root / k, t["bpm"], tags and replaygain): (k, t) for k, t in todo}
        pending, i = set(futures), 0
        while pending and not (stop is not None and stop.is_set()):  # short waits: quitting doesn't wait for a track
            finished, pending = wait(pending, timeout=0.3, return_when=FIRST_COMPLETED)
            for fut in finished:
                i += 1
                k, t = futures[fut]
                try:
                    done[k], err = fut.result(), None
                    if tags and done[k]["cues"]:
                        try:  # cues in the file too (Serato markers), for apps that don't import rekordbox.xml
                            write_cues(out_root / k, done[k]["cues"], done[k].get("loops", []))
                        except Exception:
                            log.exception("could not write cues into %s", k)
                    if tags and replaygain:
                        try:
                            write_replaygain(out_root / k, done[k].get("loudness"))
                        except Exception:
                            log.exception("could not write ReplayGain into %s", k)
                    if tags and not t.get("features") and done[k].get("features"):  # ReccoBeats doesn't know it
                        try:
                            write_estimated_features(out_root / k, done[k]["features"])
                        except Exception:
                            log.exception("could not write feature estimates into %s", k)
                except Exception as e:  # unreadable file etc.: exported without grid/cues, retried next time
                    log.exception("analysis failed: %s", k)
                    failed.append(track_label(t))
                    err = str(e)
                if progress:
                    progress(i, len(todo), track_label(t), err)
        if tags and replaygain and not (stop is not None and stop.is_set()):  # analysed earlier: measure the loudness if that analysis skipped it, write the tags
            measured = {}
            for k, _ in entries:
                if stop is not None and stop.is_set():  # quitting: each file is a full decode
                    break
                if k in done or not (a := (lib.get(k) or {}).get("analysis")):
                    continue
                try:
                    loud = a.get("loudness") or loudness(out_root / k)
                    if loud and not a.get("loudness"):
                        measured[k] = loud
                    write_replaygain(out_root / k, loud)
                except Exception:
                    log.exception("could not write ReplayGain into %s", k)
            if measured:  # keep them, so the Analyzer shows LUFS and the next run doesn't measure again
                def keep(lib_):
                    for k, loud in measured.items():
                        if (lib_.get(k) or {}).get("analysis"):
                            lib_[k]["analysis"]["loudness"] = loud
                update_library(out_root, keep)
                for k, loud in measured.items():
                    lib[k]["analysis"]["loudness"] = loud
    finally:  # also on Ctrl+C: keep what was analysed
        procs = list((getattr(ex, "_processes", None) or {}).values())  # shutdown() forgets them
        ex.shutdown(wait=False, cancel_futures=True)
        if stop is not None and stop.is_set():  # quitting: don't wait for the track each worker is on
            for proc in procs:
                proc.terminate()
        tracks = dict(entries)

        def change(lib):
            for k, t in entries:
                lib.setdefault(k, {"track": t, "analysis": None})
            for k, a in done.items():
                lib[k] = {"track": lib[k].get("track") or tracks[k], "analysis": a}
        lib = update_library(out_root, change)
    return lib, failed

