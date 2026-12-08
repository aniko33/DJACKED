"""Tags and in-file hot cues for every format, on real (1 s) files made by ffmpeg. Run: uv run pytest

The Serato Markers2 reader here is written from the format notes (github.com/Holzhaus/serato-tags, Mixxx's
SeratoMarkers2), not from djacked's writer, so a round trip checks the writer against the spec."""
import base64
import struct
import subprocess
from unittest import mock

import mutagen
import pytest

from djacked.config import FORMATS, SECTION_COLORS
from djacked.tags import fields, tag, write_cues

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64  # enough of a JPEG for the "is it an image" check
TRACK = {"id": "4uLU6hMCjMI75M1A2tKUQC", "name": "Song (Extended Mix)", "artists": ["A", "B"], "album": "LP",
         "album_artist": "A", "date": "2024-05-01", "cover": "https://i.scdn.co/image/x", "duration": 1.0,
         "track_number": 3, "disc": 1, "bpm": 124.4, "key": "Am", "camelot": "8A", "isrc": "GBAYE0601498",
         "features": {"energy": 0.81, "danceability": 0.7, "valence": 0.2, "acousticness": 0.01, "liveness": 0.1,
                      "speechiness": 0.05}}
CUES = [[0.5, "Intro"], [15.25, "Vocal"], [31.0, "Chorus"], [92.125, "Outro"]]
LOOPS = [[0.5, 15.25, "Intro loop"], [92.125, 107.5, "Outro loop"]]
CODECS = {"mp3": ["-c:a", "libmp3lame"], "m4a": ["-c:a", "aac"], "aiff": [], "flac": [], "wav": [],
          "opus": ["-c:a", "libopus"], "webm": ["-c:a", "libopus"]}


def make(tmp_path, fmt):
    f = tmp_path / f"t.{fmt}"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=1", *CODECS[fmt], str(f)], check=True)
    return f


def tagged(tmp_path, fmt):
    f = make(tmp_path, fmt)
    with mock.patch("djacked.tags.requests.get") as get:
        get.return_value.content = JPEG
        tag(f, TRACK, fmt)
    return f


def test_fields():
    f = fields(TRACK)
    assert f["TITLE"] == "Song (Extended Mix)" and f["ARTIST"] == ["A", "B"] and f["BPM"] == "124"
    assert f["INITIALKEY"] == "Am" and f["CAMELOT"] == "8A" and f["ENERGY"] == "81" and f["ISRC"] == "GBAYE0601498"
    assert f["COMMENT"] == "8A · NRG 81 · DNC 70 · VAL 20"
    assert "DISCNUMBER" in f and fields({**TRACK, "bpm": None, "isrc": ""}).get("BPM") is None  # empty dropped


@pytest.mark.parametrize("fmt", list(FORMATS))
def test_tag_every_format(tmp_path, fmt):
    f = tagged(tmp_path, fmt)
    m = mutagen.File(f) if fmt != "webm" else None
    if fmt in ("mp3", "wav", "aiff"):
        t = m.tags
        assert str(t["TIT2"]) == TRACK["name"] and t["TPE1"].text == ["A", "B"] and str(t["TBPM"]) == "124"
        assert str(t["TKEY"]) == "Am" and str(t["TXXX:CAMELOT"]) == "8A" and str(t["TSRC"]) == TRACK["isrc"]
        assert t.getall("APIC")[0].data == JPEG
    elif fmt == "m4a":
        assert m["\xa9nam"] == [TRACK["name"]] and m["tmpo"] == [124] and m["trkn"] == [(3, 0)]
        assert bytes(m["----:com.apple.iTunes:initialkey"][0]) == b"Am" and bytes(m["covr"][0]) == JPEG
    elif fmt in ("flac", "opus"):
        assert m["TITLE"] == [TRACK["name"]] and m["ARTIST"] == ["A", "B"] and m["CAMELOT"] == ["8A"]
        assert m["ENERGY"] == ["81"] and (m.pictures[0].data if fmt == "flac" else m["METADATA_BLOCK_PICTURE"])
    else:  # webm: ffmpeg metadata, no cover
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(f)],
                             capture_output=True, text=True, check=True).stdout.upper()
        assert '"CAMELOT": "8A"' in out and '"BPM": "124"' in out


def read_markers2(data):
    """Serato Markers2 content (after the GEOB / envelope) -> [(index, ms, rgb, name)] per the format notes."""
    assert data[:2] == b"\x01\x01"
    b64 = data[2:].split(b"\x00", 1)[0].replace(b"\n", b"")
    b64 += b"A" * (len(b64) % 4 == 1) + b"=" * (-len(b64) % 4)  # Serato drops the padding (Mixxx adds it back)
    raw = base64.b64decode(b64)
    assert raw[:2] == b"\x01\x01"
    i, cues = 2, []
    while i < len(raw) and raw[i] != 0:
        end = raw.index(b"\x00", i)
        name = raw[i:end].decode()
        (size,) = struct.unpack(">I", raw[end + 1:end + 5])
        body = raw[end + 5:end + 5 + size]
        if name == "CUE":
            assert body[0] == 0 and body[6] == 0 and body[10:12] == b"\x00\x00" and body[-1] == 0
            cues.append((body[1], struct.unpack(">I", body[2:6])[0], body[7:10].hex(), body[12:-1].decode()))
        elif name == "LOOP":  # 00, index, start, end, ff*4, 00, colour, 00, locked, name
            assert body[0] == 0 and body[10:14] == b"\xff" * 4 and body[14] == 0 and body[18] == 0 and body[-1] == 0
            cues.append(("loop", body[1], *struct.unpack(">II", body[2:10]), body[15:18].hex(), body[20:-1].decode()))
        i = end + 5 + size
    return cues


def unwrap(value):
    """FLAC / MP4: base64 of 'application/octet-stream\\0\\0Serato Markers2\\0' + the content."""
    raw = base64.b64decode(value + "=" * (-len(value) % 4))
    head = b"application/octet-stream\x00\x00Serato Markers2\x00"
    assert raw.startswith(head)
    return raw[len(head):]


@pytest.mark.parametrize("fmt", ["mp3", "wav", "aiff", "flac", "m4a"])
def test_serato_cues_round_trip(tmp_path, fmt):
    f = tagged(tmp_path, fmt)
    assert write_cues(f, CUES, LOOPS)
    assert write_cues(f, CUES, LOOPS)  # rewriting replaces, never duplicates
    m = mutagen.File(f)
    if fmt in ("mp3", "wav", "aiff"):
        frames = m.tags.getall("GEOB:Serato Markers2")
        assert len(frames) == 1 and len(frames[0].data) >= 470
        data = frames[0].data
    elif fmt == "flac":
        data = unwrap(m["SERATO_MARKERS_V2"][0])
    else:
        data = unwrap(bytes(m["----:com.serato.dj:markersv2"][0]).decode())
    want = [(n, round(t * 1000), SECTION_COLORS[lab][1:], lab) for n, (t, lab) in enumerate(CUES)]
    want += [("loop", n, round(a * 1000), round(b * 1000), "27aae1", lab) for n, (a, b, lab) in enumerate(LOOPS)]
    assert read_markers2(data) == want
    assert mutagen.File(f).tags is not None  # the other tags survive


def test_serato_cues_skip_opus_webm(tmp_path):
    assert write_cues(make(tmp_path, "opus"), CUES) is False


def test_serato_tools_reads_our_markers(tmp_path):
    """serato-tools (pip install serato-tools; not a djacked dependency) is the most used Serato tag library: it must
    read our cues and loops back exactly."""
    TrackCuesV2 = pytest.importorskip("serato_tools.track_cues_v2").TrackCuesV2
    f = tagged(tmp_path, "mp3")
    write_cues(f, CUES, LOOPS)
    entries = TrackCuesV2(str(f)).entries
    cues = [(e.index, e.position, e.name) for e in entries if type(e).__name__ == "CueEntry"]
    loops = [(e.index, e.startposition, e.endposition, e.name) for e in entries if type(e).__name__ == "LoopEntry"]
    assert cues == [(n, round(t * 1000), lab) for n, (t, lab) in enumerate(CUES)]
    assert loops == [(n, round(a * 1000), round(b * 1000), lab) for n, (a, b, lab) in enumerate(LOOPS)]
