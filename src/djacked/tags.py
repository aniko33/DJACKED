"""Write title/artist/cover and DJ tags (BPM, key, Camelot, energy, ...) into every supported format."""
import base64
import struct
import subprocess

import requests
from mutagen.aiff import AIFF
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, GEOB, ID3, ID3NoHeaderError, TALB, TBPM, TDRC, TIT2, TKEY, TPE1, TPE2, TPOS, TRCK, TSRC, TXXX
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.wave import WAVE

from .config import FEATURES, SECTION_COLORS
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
        "SPOTIFY_URL": f"https://open.spotify.com/track/{t['id']}", "ISRC": t.get("isrc", ""), **feats,
    }
    return {k: v for k, v in out.items() if v}


MP4_ATOMS = {"TITLE": "\xa9nam", "ARTIST": "\xa9ART", "ALBUM": "\xa9alb", "ALBUMARTIST": "aART", "DATE": "\xa9day",
             "COMMENT": "\xa9cmt"}  # ISRC goes to the iTunes freeform "ISRC" atom like other custom tags
ID3_FRAMES = {"TITLE": TIT2, "ARTIST": TPE1, "ALBUM": TALB, "ALBUMARTIST": TPE2, "TRACKNUMBER": TRCK,
              "DISCNUMBER": TPOS, "DATE": TDRC, "BPM": TBPM, "INITIALKEY": TKEY, "ISRC": TSRC}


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


# --- hot cues in the file itself (Serato "Markers2"), for apps that don't read rekordbox.xml ---
# Format reverse-engineered by github.com/Holzhaus/serato-tags and Mixxx (SeratoMarkers2). Not checked in Serato yet.
SERATO_ENVELOPE = b"application/octet-stream\x00\x00Serato Markers2\x00"  # FLAC / MP4 wrap the GEOB content in this


SERATO_LOOP_COLOR = bytes.fromhex("27aae1")  # what Serato DJ Pro writes for every saved loop


def serato_markers2(cues, loops=()):
    """GEOB 'Serato Markers2' content: hot cues A-H from [[seconds, section], ...], coloured like the TUI, and saved
    loops from [[start, end, name], ...]. LOOP layout (as serato-tools / Mixxx read it): 00, index, start ms, end ms,
    ff ff ff ff, 00, colour, 00, locked, name + 00."""
    def entry(name, data):
        return name.encode() + b"\x00" + struct.pack(">I", len(data)) + data
    body = b"\x01\x01" + entry("COLOR", b"\x00\xff\xff\xff")  # version, track colour (white = none)
    for i, (sec, lab) in enumerate(cues[:8]):
        rgb = bytes.fromhex(SECTION_COLORS.get(lab, "#ffffff")[1:])
        body += entry("CUE", b"\x00" + bytes([i]) + struct.pack(">I", max(0, round(sec * 1000))) + b"\x00" + rgb
                      + b"\x00\x00" + lab.encode() + b"\x00")
    for i, (start, end, lab) in enumerate(loops[:8]):
        body += entry("LOOP", b"\x00" + bytes([i]) + struct.pack(">II", max(0, round(start * 1000)), max(0, round(end * 1000)))
                      + b"\xff\xff\xff\xff\x00" + SERATO_LOOP_COLOR + b"\x00\x00" + lab.encode() + b"\x00")
    body += entry("BPMLOCK", b"\x00") + b"\x00"
    # base64 in 72-character lines without "=" padding: each line encodes 54 bytes
    lines = b"\n".join(base64.b64encode(body[i:i + 54]).rstrip(b"=") for i in range(0, len(body), 54))
    return (b"\x01\x01" + lines).ljust(470, b"\x00")  # Serato pads the frame to at least 470 bytes


def write_cues(path, cues, loops=()):
    """Write the analysis' hot cues (and intro/outro loops) into the file as Serato markers (mp3/aiff/wav/flac/m4a; opus/webm: Serato can't
    play them). Serato, and apps that import Serato tags (Engine DJ, Mixxx, Traktor via converters) see them."""
    fmt = str(path).rsplit(".", 1)[-1].lower()
    data = serato_markers2(cues, loops)
    if fmt in ("mp3", "wav", "aiff"):
        audio = None
        if fmt == "mp3":
            try:
                id3 = ID3(path)
            except ID3NoHeaderError:
                id3 = ID3()
        else:
            audio = WAVE(path) if fmt == "wav" else AIFF(path)
            if audio.tags is None:
                audio.add_tags()
            id3 = audio.tags
        id3.delall("GEOB:Serato Markers2")
        id3.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=data))
        audio.save() if audio is not None else id3.save(path)
    elif fmt == "flac":
        audio = FLAC(path)
        audio["SERATO_MARKERS_V2"] = [base64.b64encode(SERATO_ENVELOPE + data.rstrip(b"\x00") + b"\x00").decode()]
        audio.save()
    elif fmt == "m4a":
        audio = MP4(path)
        audio["----:com.serato.dj:markersv2"] = [MP4FreeForm(base64.b64encode(SERATO_ENVELOPE + data.rstrip(b"\x00") + b"\x00"))]
        audio.save()
    else:
        return False
    return True


# --- ReplayGain 2 (EBU R128 loudness, reference -18 LUFS): optional, players and Serato/Mixxx/Traktor can level by it ---
RG_REF, R128_REF = -18.0, -23.0  # ReplayGain 2 reference; Opus' own R128_TRACK_GAIN is relative to -23 LUFS


def write_extra(path, vals):
    """Set custom text tags {NAME: value} without touching the others: ID3 TXXX (mp3/wav/aiff), iTunes freeform
    atoms (m4a, lower-case names like other apps use), Vorbis comments (flac/opus). False for webm (no tag writer)."""
    fmt = str(path).rsplit(".", 1)[-1].lower()
    if fmt in ("mp3", "wav", "aiff"):
        audio = None
        if fmt == "mp3":
            try:
                id3 = ID3(path)
            except ID3NoHeaderError:
                id3 = ID3()
        else:
            audio = WAVE(path) if fmt == "wav" else AIFF(path)
            if audio.tags is None:
                audio.add_tags()
            id3 = audio.tags
        for k, v in vals.items():
            id3.delall(f"TXXX:{k}")
            id3.delall(f"TXXX:{k.lower()}")
            id3.add(TXXX(encoding=3, desc=k, text=v))
        audio.save() if audio is not None else id3.save(path)
    elif fmt == "m4a":
        audio = MP4(path)
        for k, v in vals.items():
            audio[f"----:com.apple.iTunes:{k.lower()}"] = [MP4FreeForm(v.encode())]
        audio.save()
    elif fmt in ("flac", "opus"):
        audio = FLAC(path) if fmt == "flac" else OggOpus(path)
        for k, v in vals.items():
            audio[k] = [v]
        audio.save()
    else:
        return False
    return True


def write_replaygain(path, loud):
    """REPLAYGAIN_TRACK_GAIN / _PEAK from analysis["loudness"] ({"lufs", "peak"}); Opus also gets R128_TRACK_GAIN
    (Q7.8 fixed point, what Opus decoders apply). The audio itself is never changed.
    Returns False for formats without tags (webm) or no measurement."""
    if not loud or loud.get("lufs") is None:
        return False
    vals = {"REPLAYGAIN_TRACK_GAIN": f"{RG_REF - loud['lufs']:+.2f} dB"}
    if loud.get("peak") is not None:
        vals["REPLAYGAIN_TRACK_PEAK"] = f"{loud['peak']:.6f}"
    if str(path).lower().endswith(".opus"):
        vals["R128_TRACK_GAIN"] = str(round((R128_REF - loud["lufs"]) * 256))
    return write_extra(path, vals)


def write_estimated_features(path, feats):
    """The analysis' local DJ feature estimates (0..1) as 0-100 tags, for tracks ReccoBeats doesn't know, marked
    DJACKED_FEATURES=estimated: they are rough (see docs/analysis.md), unlike ReccoBeats' values."""
    vals = {k.upper(): str(round(feats[k] * 100)) for k, _ in FEATURES if feats.get(k) is not None}
    return bool(vals) and write_extra(path, {**vals, "DJACKED_FEATURES": "estimated"})
