"""DJ audio features (energy, danceability, ...) from ReccoBeats, cached per track id."""
import requests

from .config import CAMELOT, PITCHES
from .util import cache_get, cache_put


def add_features(tracks):
    """Attach energy/danceability/... from ReccoBeats (free, no key): Spotify closed its audio-features API in 2024."""
    found = cache_get("features") or {}  # a track's features never change: only ask for new ones
    todo = [t["id"] for t in tracks if t["id"] not in found]  # misses aren't cached: ReccoBeats may add them later
    for i in range(0, len(todo), 40):  # API max is 40 ids per request
        try:
            r = requests.get("https://api.reccobeats.com/v1/audio-features",
                             params={"ids": ",".join(todo[i:i + 40])}, timeout=30)
            r.raise_for_status()
            found |= {f["href"].rsplit("/", 1)[-1]: f for f in r.json().get("content", [])}
        except (requests.RequestException, ValueError):
            pass  # features are nice-to-have; missing ones show as "-"
    if todo:
        cache_put("features", found)
    for t in tracks:
        f = t["features"] = found.get(t["id"], {})
        # Liked Songs come without Spotify's bpm/key: fall back to ReccoBeats' tempo/key/mode
        if not t["bpm"] and f.get("tempo"):
            t["bpm"] = f["tempo"]
        if not t["key"] and f.get("key") in range(12) and f.get("mode") in (0, 1):  # null/-1 = no key
            t["key"] = PITCHES[f["key"]] + ("" if f["mode"] else "m")
            t["camelot"] = CAMELOT[f["mode"]][f["key"]]
            t["key_estimated"] = True  # ReccoBeats' key disagrees with Spotify's ~half the time (often relative maj/min)
