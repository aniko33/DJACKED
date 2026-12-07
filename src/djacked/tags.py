"""Write title/artist/cover and DJ tags (BPM, key, Camelot, energy, ...) into every supported format."""
import base64
import subprocess

import requests
from mutagen.aiff import AIFF
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TBPM, TDRC, TIT2, TKEY, TPE1, TPE2, TPOS, TRCK, TXXX
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.wave import WAVE

from .config import FEATURES
from .logs import log


def fields(t):
    """All tags as {VORBIS-STYLE NAME: str or [str]}; empty values dropped."""
    f = t["features"]
    feats = {k.upper(): str(round(f[k] * 100)) for k, _ in FEATURES if f.get(k) is not None}
    summary = " · ".join([t["camelot"]] * bool(t["camelot"]) + [f"{s.upper()} {round(f[k] * 100)}" for k, s in FEATURES[:3] if f.get(k) is not None])
    out = {
        "TITLE": t["name"], "ARTIST": t["artists"], "ALBUM": t["album"], "ALBUMARTIST": t["album_artist"],
        "TRACKNUMBER": str(t["track_number"] or ""), "DISCNUMBER": str(t["disc"] or ""), "DATE": t["date"],
        "BPM": str(round(t["bpm"])) if t["bpm"] else "", "INITIALKEY": t["key"], "CAMELOT": t["camelot"],
        "COMMENT": summary,  # rekordbox/Serato show the comment column: camelot + energy at a glance
        "SPOTIFY_URL": f"https://open.spotify.com/track/{t['id']}", **feats,
    }
    return {k: v for k, v in out.items() if v}


MP4_ATOMS = {"TITLE": "\xa9nam", "ARTIST": "\xa9ART", "ALBUM": "\xa9alb", "ALBUMARTIST": "aART", "DATE": "\xa9day",
             "COMMENT": "\xa9cmt"}
ID3_FRAMES = {"TITLE": TIT2, "ARTIST": TPE1, "ALBUM": TALB, "ALBUMARTIST": TPE2, "TRACKNUMBER": TRCK,
              "DISCNUMBER": TPOS, "DATE": TDRC, "BPM": TBPM, "INITIALKEY": TKEY}


def tag(path, t, fmt):
    """Write fields(t) and the cover into the file at path, the right way for its format."""
    tags = fields(t)
    cover = None
    if t["cover"]:  # best-effort: a network hiccup must not throw away a finished download
        try:
            r = requests.get(t["cover"], timeout=20)
            r.raise_for_status()
            cover = r.content if r.content[:3] == b"\xff\xd8\xff" else None  # JPEG only (not an error page)
        except requests.RequestException as e:
            log.warning("no cover for %s: %s", t["name"], e)
    if fmt in ("mp3", "wav", "aiff"):
        audio = {"wav": WAVE, "aiff": AIFF}[fmt](path) if fmt != "mp3" else None
        id3 = ID3()
        if audio is not None:
            if audio.tags is None:
                audio.add_tags()
            id3 = audio.tags
        for k, v in tags.items():
            if k in ID3_FRAMES:
                id3.add(ID3_FRAMES[k](encoding=3, text=v))
            elif k == "COMMENT":
                id3.add(COMM(encoding=3, lang="eng", desc="", text=v))
            else:
                id3.add(TXXX(encoding=3, desc=k, text=v))
        if cover:
            id3.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
        audio.save() if audio is not None else id3.save(path)
    elif fmt == "m4a":
        audio = MP4(path)
        for k, v in tags.items():
            if k in MP4_ATOMS:
                audio[MP4_ATOMS[k]] = v if isinstance(v, list) else [v]
            elif k == "BPM":
                audio["tmpo"] = [int(v)]
            elif k in ("TRACKNUMBER", "DISCNUMBER"):
                audio["trkn" if k == "TRACKNUMBER" else "disk"] = [(int(v), 0)]
            else:  # iTunes freeform atoms; "initialkey" is what Mixed In Key / rekordbox use
                name = "initialkey" if k == "INITIALKEY" else k
                vals = v if isinstance(v, list) else [v]
                audio[f"----:com.apple.iTunes:{name}"] = [MP4FreeForm(x.encode()) for x in vals]
        if cover:
            audio["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        audio.save()
    elif fmt in ("flac", "opus"):
        audio = FLAC(path) if fmt == "flac" else OggOpus(path)
        for k, v in tags.items():
            audio[k] = v if isinstance(v, list) else [v]
        if cover:
            pic = Picture()
            pic.type, pic.mime, pic.data = 3, "image/jpeg", cover
            if fmt == "flac":
                audio.add_picture(pic)
            else:
                audio["METADATA_BLOCK_PICTURE"] = [base64.b64encode(pic.write()).decode()]
        audio.save()
    else:  # webm: mutagen can't write Matroska; ffmpeg remux (no re-encode). WebM forbids attachments → no cover.
        out = path.with_name(path.stem + ".tag.webm")
        meta = [a for k, v in tags.items() for a in ("-metadata", f"{k}={'; '.join(v) if isinstance(v, list) else v}")]
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-map", "0", "-c", "copy", *meta, str(out)],
                       check=True, capture_output=True)
        out.replace(path)
