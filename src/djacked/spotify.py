"""Spotify via SpotAPI (unofficial web-player API, no Premium): login, library, playlists, Liked Songs."""
import json
import re

from spotapi import Config, Login, NoopLogger, PrivatePlaylist, PublicPlaylist, Song, TLSClient, User

from .config import BROWSERS, PAGE, SESSION
from .logs import log


def _login(cookie):
    """SpotAPI login from an sp_dc cookie, through a Chrome-like TLS client."""
    client = TLSClient("chrome120", "", auto_retries=3)
    return Login.from_cookies({"identifier": "me", "cookies": {"sp_dc": cookie}}, Config(logger=NoopLogger(), client=client))


def session():
    """The saved logged-in session, or None."""
    try:
        return _login(json.loads(SESSION.read_text())["sp_dc"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):  # corrupt file: start as guest instead of crashing
        log.warning("unreadable %s: ignored (log in again)", SESSION)
        return None


def save_login(cookie):
    """Check the sp_dc cookie with Spotify and save it (mode 600). Returns the login; raises if rejected."""
    login = _login(cookie.strip())
    if not login_valid(login):
        raise RuntimeError("Spotify rejected that cookie (expired or copied wrong).")
    SESSION.parent.mkdir(parents=True, exist_ok=True)
    SESSION.touch(mode=0o600)  # it's a password-equivalent; keep it private
    SESSION.write_text(json.dumps({"sp_dc": cookie.strip()}))
    return login


def login_valid(login):
    """Does Spotify still accept this session? (False for an expired or wrong cookie, or no connection.)"""
    try:  # SpotAPI's verify_login() hits a plan page Spotify removed (404), so check the profile instead
        return bool(User(login).get_user_info().get("profile"))
    except Exception:  # a bad cookie gets an HTML login page back, which SpotAPI reports as "Invalid JSON"
        return False


def logout():
    """Forget the saved cookie."""
    SESSION.unlink(missing_ok=True)


def login_from_browser():
    """Find a logged-in Spotify session (sp_dc cookie) in the user's own browsers on this computer,
    the same way `yt-dlp --cookies-from-browser` does. Returns (login, browser name)."""
    from yt_dlp.cookies import YDLLogger, extract_cookies_from_browser

    class Quiet(YDLLogger):
        def debug(self, *a, **k): pass
        info = warning = error = debug

    for browser in BROWSERS:
        try:
            jar = extract_cookies_from_browser(browser, logger=Quiet())
        except Exception:  # browser not installed / profile locked / keyring refused
            continue
        for c in jar:
            if c.name == "sp_dc" and c.domain.endswith("spotify.com") and c.value:
                try:
                    return save_login(c.value), browser
                except RuntimeError:
                    continue  # expired session in this browser; try the next one
    raise RuntimeError("No logged-in Spotify found in your browsers. Log in at open.spotify.com first, "
                       "or paste the sp_dc cookie by hand.")


def my_playlists(login):
    """[(name, uri)] of playlists in the user's library, plus Liked Songs."""
    found = {"liked": "Liked Songs"}

    def walk(o):  # library response is deeply nested and changes often; just collect every playlist entity
        if isinstance(o, dict):
            uri = o.get("uri")
            if isinstance(uri, str) and uri.startswith("spotify:playlist:") and isinstance(o.get("name"), str):
                found.setdefault(uri, o["name"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(PrivatePlaylist(login).get_library(500))
    return [(name, uri) for uri, name in found.items()]


def _track(item):
    """Normalize a playlist/library item to a flat dict; None for episodes, local files, unavailable or odd tracks."""
    try:
        return _parse(item)
    except (KeyError, TypeError, IndexError, AttributeError):  # Spotify left a field out: skip this one track
        log.warning("skipped an unreadable playlist item: %.300s", item)
        return None


def _parse(item):
    wrap = item.get("itemV2") or item.get("track") or item.get("item") or {}  # playlists: itemV2.data; Liked Songs: track.data + track._uri; search: item.data
    d = wrap.get("data") or {}
    uri = d.get("uri") or wrap.get("_uri") or ""
    if d.get("__typename") != "Track" or not uri.startswith("spotify:track:"):
        return None
    album = d.get("albumOfTrack") or {}
    covers = (album.get("coverArt") or {}).get("sources") or []
    key = (d.get("playlistAudioAttributes") or {}).get("key") or {}
    artists = [a["profile"]["name"] for a in d["artists"]["items"]] or ["?"]
    return {
        "id": uri.split(":")[-1],
        "name": d["name"],
        "artists": artists,
        "album": album.get("name", ""),
        "album_artist": next((a["profile"]["name"] for a in (album.get("artists") or {}).get("items", [])), artists[0]),
        "date": ((album.get("date") or {}).get("isoString") or "")[:10],
        "cover": max(covers, key=lambda c: c.get("width") or 0)["url"] if covers else None,
        "duration": (d.get("trackDuration") or d.get("duration"))["totalMilliseconds"] / 1000,
        "track_number": d.get("trackNumber"),
        "disc": d.get("discNumber"),
        "bpm": (d.get("playlistAudioAttributes") or {}).get("bpm"),
        "key": key.get("key", "") + ("m" if key.get("mode") == "MODE_MINOR" else ""),
        "camelot": (key.get("camelotKey") or {}).get("value", ""),
        "camelot_color": (key.get("camelotKey") or {}).get("color"),
        "features": {},
    }


def playlist_id(source):
    """'liked' or the playlist id from a URL/URI/ID. Anything else raises ValueError right away (it used to go to
    Spotify as an id and come back as a vague request error)."""
    s = source.strip()
    if s.lower() in ("liked", "spotify:liked"):
        return "liked"
    if m := re.search(r"playlist[/:]([A-Za-z0-9]{22})", s):
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9]{22}", s):  # Spotify ids are 22 base-62 characters
        return s
    if m := re.search(r"(track|album|artist|episode|show)[/:]", s):
        raise ValueError(f"that's a Spotify {m.group(1)} link, not a playlist: djacked search finds songs "
                         f"(djacked search <title / artist>)")
    raise ValueError(f"not a Spotify playlist link, URI or id: {s} (or 'liked' for your Liked Songs)")


def load(source, login=None):
    """Return (playlist name, [track dicts]) for a playlist URL/URI/ID or 'liked'."""
    if playlist_id(source) == "liked":
        if not login:
            raise RuntimeError("Liked Songs needs a saved account: log in first.")
        items = [i for page in PrivatePlaylist(login).paginate_saved_tracks() for i in page["items"]]
        name = "Liked Songs"
    else:
        pl = PublicPlaylist(playlist_id(source), **({"client": login.client} if login else {}))
        items, offset, total, name = [], 0, 1, ""
        while offset < total:
            data = pl.get_playlist_info(limit=PAGE, offset=offset)["data"]["playlistV2"]
            if "content" not in data:  # e.g. {"__typename": "NotFound"}
                raise RuntimeError("Playlist not found (wrong link, or private: log in first).")
            name, total = data["name"], data["content"]["totalCount"]
            items += data["content"]["items"]
            offset += PAGE
    tracks = list({t["id"]: t for t in map(_track, items) if t}.values())  # drop duplicates, keep order
    for t in tracks:
        t["playlist"] = name  # download folder
    return name, tracks


def search(query, limit=10, login=None):
    """Spotify catalogue search (no login needed): [track dicts], 'Search' as their playlist folder."""
    song = Song(client=login.client) if login else Song()
    items = song.query_songs(query, limit=limit)["data"]["searchV2"]["tracksV2"]["items"]
    tracks = [t for t in map(_track, items) if t]
    for t in tracks:
        t["playlist"] = "Search"
    return tracks
