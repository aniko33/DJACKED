"""Constants shared by every part of djacked: paths, audio formats, keys, DJ features, colours."""
import os
import sys
from pathlib import Path


if sys.platform == "win32":  # where Windows apps keep settings (roaming) and caches (local)
    CONFIG = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "djacked"
    CACHE = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "djacked" / "cache"
else:
    CONFIG = Path.home() / ".config" / "djacked"
    CACHE = Path.home() / ".cache" / "djacked"  # playlists, library list, ReccoBeats features: instant reloads
SESSION = CONFIG / "session.json"
SETTINGS = SESSION.with_name("settings.json")  # {"format", "out", "export"}; empty export = the download folder
# renamed from djacker: move the old login/settings/cache over once
for _old, _new in ((SESSION.parent.with_name("djacker"), SESSION.parent), (CACHE.with_name("djacker"), CACHE)):
    if _old.is_dir() and not _new.exists():
        _old.rename(_new)
PAGE = 343  # SpotAPI's max page size for fetchPlaylist

# name -> (label, tip). The source is always YouTube's ~130-160 kbps Opus stream.
FORMATS = {
    "mp3": ("MP3 320k", "plays everywhere: CDJs, rekordbox, Serato, cars. Re-encoded from YouTube's Opus, so a tiny quality loss."),
    "m4a": ("M4A AAC", "YouTube's own AAC stream (~128k), usually not re-encoded. Plays in rekordbox, CDJs, Serato, Apple; smaller than MP3."),
    "aiff": ("AIFF", "uncompressed like WAV but with proper tags: the classic rekordbox/CDJ lossless choice. No quality gain, ~10 MB/min."),
    "flac": ("FLAC", "lossless copy of the YouTube audio: no quality gain over the source, ~3x bigger than MP3. Good for DAWs; CDJ-2000NXS2+/rekordbox read it."),
    "wav": ("WAV", "uncompressed (~10 MB/min), no quality gain. Works on old CDJs and every DAW, but many apps ignore its tags."),
    "opus": ("Opus", "YouTube's original audio, not re-encoded: best quality per MB. CDJs and rekordbox can't play it."),
    "webm": ("WebM", "the untouched YouTube stream (Opus in WebM). Same audio as Opus; few DJ apps read it; no cover art."),
}
PITCHES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Camelot wheel by pitch class: [minor (A), major (B)]
CAMELOT = [["5A", "12A", "7A", "2A", "9A", "4A", "11A", "6A", "1A", "8A", "3A", "10A"],
           ["8B", "3B", "10B", "5B", "12B", "7B", "2B", "9B", "4B", "11B", "6B", "1B"]]
# (tag name, short column name); values 0-100
FEATURES = [("energy", "nrg"), ("danceability", "dnc"), ("valence", "val"),
            ("acousticness", "aco"), ("liveness", "liv"), ("speechiness", "spc")]


AUDIO_SR = 22050  # analysis rate: plenty for beats/keys, half the memory of 44.1 kHz
# hot cue colour + one-letter tag (collection column) per section
SECTION_COLORS = {"Intro": "#5f87af", "Vocal": "#5fd7af", "Chorus": "#ff9f43", "Bridge": "#af87ff",
                  "Breakdown": "#87afd7", "Drop": "#ff5f5f", "Outro": "#5f87af"}
SECTION_TAGS = {"Intro": "I", "Vocal": "V", "Chorus": "C", "Bridge": "B", "Breakdown": "K", "Drop": "D", "Outro": "O"}


LIBRARY = "djacked-library.json"  # in the output folder: every exported track + its analysis (re-export is instant)
KINDS = {"mp3": "MP3 File", "m4a": "M4A File", "aiff": "AIFF File", "flac": "FLAC File", "wav": "WAV File",
         "opus": "OPUS File", "webm": "WEBM File"}


BROWSERS = ("chromium", "chrome", "brave", "firefox", "edge", "vivaldi", "opera")
