"""Find each track on YouTube (SoundCloud as fallback), download it in the chosen format, tag it.

Several tracks download in parallel; progress comes back as events from a generator."""
import glob
import queue
import re
import subprocess
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yt_dlp

from .library import remember
from .logs import YtdlpLogger, log
from .tags import tag
from .tracks import track_base, track_label
from .util import Control, Stopped


def _norm(text):
    """Lower-case alphanumerics only, to compare titles loosely ("Song (Live)!" ~ "song live")."""
    return re.sub(r"[\W_]+", "", text.lower())


# other versions of a song: only wanted if the Spotify title says so too
VERSIONS = ("karaoke", "instrumental", "cover", "nightcore", "sped up", "speed up", "slowed", "reverb", "8d",
            "acapella", "a cappella", "live", "remix", "bass boosted", "tutorial", "reaction")


def other_version(c, t):
    """True if the upload's title names a version (karaoke, live, remix, ...) the Spotify track isn't."""
    title, want = c["title"].lower(), t["name"].lower()
    if re.search(r"mix|dub|edit|rework|version|vip", want):  # Spotify's "X Mix"/"X Dub" is often uploaded as "X Remix"
        want += " remix"
    return any(re.search(rf"\b{re.escape(w)}\b", title) and not re.search(rf"\b{re.escape(w)}\b", want) for w in VERSIONS)


def search_audio(site, query, duration_s):
    """yt-dlp search ('ytsearch8', 'scsearch6') -> [{url, title, by, duration, source}], closest length first."""
    opts = {"logger": YtdlpLogger(), "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
            "extract_flat": "in_playlist", "ignoreerrors": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        entries = (ydl.extract_info(f"{site}:{query}", download=False) or {}).get("entries") or []
    found = [{"url": e["url"], "title": e.get("title") or "?", "by": e.get("uploader") or e.get("channel") or "?",
              "duration": float(e["duration"]), "source": "SoundCloud" if site.startswith("sc") else "YouTube"}
             for e in entries if e and e.get("duration") and e.get("url")]
    return sorted(found, key=lambda c: abs(c["duration"] - duration_s))


def search_ytmusic(query, top=4):
    """YouTube Music 'songs' search: official audio first (not videos, lyric videos or covers). Yields candidates
    lazily: search results carry no length/artist, so each one is looked up (no download) only when needed."""
    # playlistend: without it yt-dlp pages through every result (~17 s) though only the first few are used
    opts = {"logger": YtdlpLogger(), "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
            "extract_flat": "in_playlist", "ignoreerrors": True, "playlistend": top}
    with yt_dlp.YoutubeDL(opts) as ydl:
        url = f"https://music.youtube.com/search?q={urllib.parse.quote(query)}#songs"
        entries = (ydl.extract_info(url, download=False) or {}).get("entries") or []
        for e in [e for e in entries if e and e.get("url")][:top]:
            info = ydl.extract_info(e["url"], download=False, process=False) or {}
            if info.get("duration"):
                yield {"url": e["url"], "title": info.get("title") or "?",
                       "by": info.get("artist") or info.get("uploader") or info.get("channel") or "?",
                       "duration": float(info["duration"]), "source": "YouTube Music"}


def find_audio(t, out_base, fmt, hook=None, choose=None, ask=False):
    """Find and download a track: YouTube Music (by ISRC, then by name), then YouTube, then SoundCloud. A sure match is within 30 s of Spotify's
    length (longer/shorter = live, extended, other edit) and has the song name in its title. Without one,
    choose(candidates) lets the user pick (TUI; returns one or None = skip); without choose, the closest length
    within 30 s is taken. ask=True: always let choose() pick. Saves out_base.<fmt>; returns the candidate used, or None."""
    dur, artists = t["duration"], " ".join(t["artists"])
    name = _norm(re.split(r" \(| - ", t["name"])[0])  # "Song (Extended Mix)" / "Song - Remastered" -> "song"

    by = _norm(t["artists"][0]) if t["artists"] else ""

    def sure(c):  # empty name/artist (symbols only): that check passes
        return (abs(c["duration"] - dur) <= 30 and name in _norm(c["title"]) and not other_version(c, t)
                and (by in _norm(c["title"] + c["by"]) or c["by"] == "?"))  # same title, other artist = other song
    searches = [("ytmusic", t["isrc"])] if t.get("isrc") else []  # the ISRC names the exact recording
    searches += [("ytmusic", f"{artists} {t['name']}"), ("ytsearch8", f"{artists} - {t['name']} audio"),
                 ("scsearch6", f"{artists} {t['name']}")]
    seen, tried = [], set()
    for site, query in searches:
        if site == "ytmusic":
            # lazy, in YouTube Music's own (good) order; an ISRC is the exact recording or nothing: only its first hit
            found = search_ytmusic(query, top=1 if query == t.get("isrc") else 4)
        else:  # official "Artist - Topic" uploads (the label's own audio) first, then the closest length
            found = sorted(search_audio(site, query, dur), key=lambda c: not c["by"].endswith(" - Topic"))
        for c in found:
            seen.append(c)
            if not ask and c["url"] not in tried and sure(c):
                tried.add(c["url"])
                if fetch_audio(c, out_base, fmt, hook):
                    return c
    # plausible versions only (an extended mix can be minutes longer); hour-long DJ mixes are never the track
    seen = sorted((c for c in {c["url"]: c for c in seen}.values() if dur / 2 <= c["duration"] <= dur * 2 + 60),
                  key=lambda c: abs(c["duration"] - dur))
    if choose:
        pick = choose(seen[:10]) if seen else None
        return pick if pick and fetch_audio(pick, out_base, fmt, hook) else None
    for c in seen:
        if abs(c["duration"] - dur) <= 30 and not other_version(c, t) and fetch_audio(c, out_base, fmt, hook):
            return c
    return None


def leftovers(out_base):
    """Files yt-dlp made (or left half-done) for out_base: out_base.<ext>, out_base.<ext>.part, ..."""
    return list(Path(out_base).parent.glob(glob.escape(Path(out_base).name) + ".*"))


def fetch_audio(c, out_base, fmt, hook=None):
    """Download one candidate as out_base.<fmt>; False if it's blocked/removed/unavailable."""
    for old in leftovers(out_base):  # a failed earlier candidate: never resume into another upload's bytes
        old.unlink(missing_ok=True)
    opts = {"logger": YtdlpLogger(), "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
            "continuedl": False, "outtmpl": str(out_base) + ".%(ext)s", "progress_hooks": [hook] if hook else []}
    if fmt == "webm":
        opts["format"] = "bestaudio[ext=webm]/bestaudio"  # YouTube: the original stream; SoundCloud has no webm
    else:
        # m4a: prefer YouTube's AAC stream so yt-dlp just remuxes; aiff: yt-dlp can't write it, convert from wav below
        opts["format"] = "bestaudio[ext=m4a]/bestaudio" if fmt == "m4a" else "bestaudio/best"
        pp = {"key": "FFmpegExtractAudio", "preferredcodec": "wav" if fmt == "aiff" else fmt}
        if fmt == "mp3":
            pp["preferredquality"] = "320"
        if fmt in ("flac", "wav", "aiff"):  # Opus decodes to 32-bit float; 16-bit keeps files sane (source is lossy anyway)
            opts["postprocessor_args"] = {"extractaudio": ["-sample_fmt", "s16"]}
        opts["postprocessors"] = [pp]
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(c["url"], download=True)
        webm = Path(f"{out_base}.webm")
        if fmt == "webm" and not webm.exists():  # SoundCloud mp3/opus: put it in WebM as Opus
            src = next(f for f in leftovers(out_base) if f != webm)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-c:a", "libopus", "-b:a", "160k", str(webm)],
                           check=True, capture_output=True)
            src.unlink()
        if fmt == "aiff":
            wav = Path(f"{out_base}.wav")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "pcm_s16be", f"{out_base}.aiff"],
                           check=True, capture_output=True)
            wav.unlink()
        return True
    except yt_dlp.utils.DownloadError:
        log.warning("candidate failed: %s %s", c["source"], c["url"])
        return False


def repick(out_root, final, t, choose):
    """Replace a downloaded file with the upload the user picks from all candidates (same format, re-tagged).
    The old file stays until the new one is complete. Returns True if replaced."""
    final = Path(final)
    fmt = final.suffix[1:]
    tmp = final.with_name(f"{final.stem}.part.{fmt}")
    tmp.unlink(missing_ok=True)
    if not find_audio(t, tmp.with_suffix(""), fmt, choose=choose, ask=True):
        return False
    tag(tmp, t, fmt)
    tmp.replace(final)
    remember(out_root, final, t)  # new audio: its analysis is reset
    return True


def download(tracks, out_root, fmt="mp3", ctl=None, jobs=1, choose=None):
    """Download tracks into out_root/<playlist>/ with `jobs` parallel workers.
    Yields (position, label, status) as they happen (not in order); status is 'start', 'NN%', 'ok', 'skip'
    or 'FAILED: ...'. Raises Stopped if ctl.stop() was called. choose(track, candidates): see find_audio."""
    ctl = ctl or Control()
    events = queue.Queue()
    bases, dupes = set(), set()  # two tracks with the same "artists - title" (or cut to the same 150 chars)
    for pos, t in enumerate(tracks, 1):  # would write one file at once: the later ones are skipped
        b = track_base(out_root, t)
        (dupes.add(pos) if b in bases else bases.add(b))

    def job(pos, t):
        label = track_label(t)
        try:
            ctl.checkpoint()
            base = track_base(out_root, t)
            base.parent.mkdir(parents=True, exist_ok=True)
            final = Path(f"{base}.{fmt}")
            if final.exists() or pos in dupes:
                events.put((pos, label, "skip"))
                return
            events.put((pos, label, "start"))
            last = [-1]

            def hook(d):  # yt-dlp progress: pause/stop point + percentage
                ctl.checkpoint()
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if d.get("status") == "downloading" and total:
                    pct = min(99, int(d.get("downloaded_bytes", 0) * 100 / total))
                    if pct != last[0]:
                        last[0] = pct
                        events.put((pos, label, f"{pct}%"))

            tmp = Path(f"{base}.part.{fmt}")  # renamed only when complete, so an interrupted run never looks "done"
            tmp.unlink(missing_ok=True)
            if not find_audio(t, tmp.with_suffix(""), fmt, hook, choose and (lambda cands: choose(t, cands))):
                raise RuntimeError("no match on YouTube or SoundCloud" + (" (or skipped)" if choose else " with a similar length"))
            tag(tmp, t, fmt)
            tmp.replace(final)
            remember(out_root, final, t)
            events.put((pos, label, "ok"))
        except Stopped:
            pass
        except Exception as e:  # keep going; report at the end
            log.exception("download failed: %s", label)
            events.put((pos, label, f"FAILED: {e}"))
        finally:
            events.put((pos, label, None))  # this job is over

    pool = ThreadPoolExecutor(max_workers=max(1, jobs))
    finished = 0
    try:
        for pos, t in enumerate(tracks, 1):
            pool.submit(job, pos, t)
        while finished < len(tracks):
            try:
                pos, label, status = events.get(timeout=0.2)  # timeout keeps Ctrl+C responsive
            except queue.Empty:
                continue
            if status is None:
                finished += 1
            else:
                yield pos, label, status
    finally:  # normal end, Stopped, Ctrl+C or the consumer giving up: make workers abort and wait for them
        if finished < len(tracks):
            ctl.stop()
        pool.shutdown(wait=True, cancel_futures=True)
    if ctl.stopped:
        raise Stopped()
