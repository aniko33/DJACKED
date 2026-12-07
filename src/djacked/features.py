"""DJ audio features (energy, danceability, ...) from ReccoBeats, cached per track id."""
import requests

from .config import CAMELOT, PITCHES
from .util import cache_get, cache_put


def recco(endpoint, ids):
    """{spotify id: ReccoBeats item} for ids it knows; misses are left out (and not cached: it may add them later)."""
    found = {}
    for i in range(0, len(ids), 40):  # API max is 40 ids per request
        try:
            r = requests.get(f"https://api.reccobeats.com/v1/{endpoint}", params={"ids": ",".join(ids[i:i + 40])}, timeout=30)
            r.raise_for_status()
            found |= {f["href"].rsplit("/", 1)[-1]: f for f in r.json().get("content", [])}
        except (requests.RequestException, ValueError):
            pass  # nice-to-have: missing features show as "-", a missing ISRC only skips that search
    return found


def add_features(tracks):
    """Attach energy/danceability/... (and the ISRC, for matching) from ReccoBeats (free, no key): Spotify closed its
    audio-features API in 2024 and its web player data has no ISRC."""
    found = cache_get("features") or {}  # a track's features never change: only ask for new ones
    todo = [t["id"] for t in tracks if t["id"] not in found]
    if todo:
        found |= recco("audio-features", todo)
        cache_put("features", found)
    isrcs = cache_get("isrc") or {}
    todo = [t["id"] for t in tracks if t["id"] not in isrcs]
    if todo:
        isrcs |= {k: v["isrc"] for k, v in recco("track", todo).items() if v.get("isrc")}
        cache_put("isrc", isrcs)
    for t in tracks:
        if isrcs.get(t["id"]):
            t["isrc"] = isrcs[t["id"]]
    for t in tracks:
        f = t["features"] = found.get(t["id"], {})
        # Liked Songs come without Spotify's bpm/key: fall back to ReccoBeats' tempo/key/mode
        if not t["bpm"] and f.get("tempo"):
            t["bpm"] = f["tempo"]
        if not t["key"] and f.get("key") in range(12) and f.get("mode") in (0, 1):  # null/-1 = no key
            t["key"] = PITCHES[f["key"]] + ("" if f["mode"] else "m")
            t["camelot"] = CAMELOT[f["mode"]][f["key"]]
            t["key_estimated"] = True  # ReccoBeats' key disagrees with Spotify's ~half the time (often relative maj/min)
