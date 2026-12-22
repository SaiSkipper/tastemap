"""Read a playlist from YouTube, YouTube Music or Spotify. No accounts or API keys.

    playlist = read_playlist("https://open.spotify.com/playlist/...")

The network calls are passed in (``fetch_youtube``, ``fetch_html``) so tests can
replace them with canned data.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlparse

from .models import Playlist, Track
from .titles import parse_title, split_artists

FetchYouTube = Callable[[str], dict[str, Any]]
FetchHtml = Callable[[str], str]


class PlaylistError(Exception):
    """The playlist could not be read. The message is fit to show the user."""


def read_playlist(
    url: str,
    fetch_youtube: FetchYouTube | None = None,
    fetch_html: FetchHtml | None = None,
) -> Playlist:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    # Exact host match: "evilyoutube.com" or "youtube.com.evil.net" must not count as YouTube,
    # and only http(s) links are ever handed to yt-dlp.
    if parsed.scheme in ("http", "https"):
        if host == "open.spotify.com":
            return _read_spotify(url, fetch_html or _http_get)
        if host in YOUTUBE_HOSTS:
            return _read_youtube(url, fetch_youtube or _yt_dlp_flat)
    raise PlaylistError("Use a YouTube, YouTube Music or Spotify playlist link.")


YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"})


# ---------------------------------------------------------------- YouTube
def _read_youtube(url: str, fetch: FetchYouTube) -> Playlist:
    if "list=" not in url:
        raise PlaylistError("That's a single video. Open the playlist and copy its link (it contains 'list=').")
    try:
        info = fetch(url)
    except Exception as exc:  # yt-dlp raises many kinds of errors
        raise PlaylistError(_youtube_problem(str(exc))) from exc
    tracks = []
    for entry in info.get("entries") or []:
        if not entry or not entry.get("title") or entry.get("title") in ("[Private video]", "[Deleted video]"):
            continue
        artists, song = parse_title(entry["title"], entry.get("channel") or entry.get("uploader"))
        tracks.append(Track(title=song, artists=artists, video_id=entry.get("id"), duration=entry.get("duration")))
    if not tracks:
        raise PlaylistError("The playlist is empty or private.")
    return Playlist(name=info.get("title") or "YouTube playlist", source="YouTube", tracks=tracks)


def _youtube_problem(message: str) -> str:
    """'ERROR: [youtube:tab] PLxx: YouTube said: The playlist does not exist.' -> something to show."""
    if re.search(r"urlopen error|getaddrinfo|timed out|Network is unreachable|name resolution", message, re.I):
        return "Couldn't reach YouTube. Check your internet connection."
    message = re.sub(r"^ERROR:\s*", "", message.strip())
    message = re.sub(r"^\[[^\]]+\]\s*[^\s:]+:\s*", "", message)  # "[youtube:tab] PLxx: "
    message = re.sub(r"^YouTube said:\s*", "", message)
    return f"Couldn't open the YouTube playlist: {message}"


class _Silent:
    """yt-dlp prints errors itself even when quiet; TasteMap shows its own message instead."""

    def debug(self, msg: str) -> None: ...
    def info(self, msg: str) -> None: ...
    def warning(self, msg: str) -> None: ...
    def error(self, msg: str) -> None: ...


def _yt_dlp_flat(url: str) -> dict[str, Any]:
    import yt_dlp

    options = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True,
               "logger": _Silent()}
    with yt_dlp.YoutubeDL(options) as ydl:
        return ydl.sanitize_info(ydl.extract_info(url, download=False))


# ---------------------------------------------------------------- Spotify
_SPOTIFY_ID = re.compile(r"/(playlist|album)/([A-Za-z0-9]{10,})")


def _read_spotify(url: str, fetch: FetchHtml) -> Playlist:
    """Spotify's public embed page carries the track list as JSON (the first 50–100 songs)."""
    match = _SPOTIFY_ID.search(urlparse(url).path)
    if not match:
        raise PlaylistError("Copy the link of a Spotify playlist or album (Share → Copy link).")
    kind, item_id = match.groups()
    try:
        html = fetch(f"https://open.spotify.com/embed/{kind}/{item_id}")
    except Exception as exc:
        raise PlaylistError(f"Couldn't reach Spotify: {exc}") from exc
    data = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    if not data:
        raise PlaylistError("Spotify didn't return the playlist. Is it public?")
    try:
        props = json.loads(data.group(1))["props"]["pageProps"]
        missing = bool(props.get("status")) and not props.get("state")  # a wrong or private link
        entity = None if missing else props["state"]["data"]["entity"]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise PlaylistError("Spotify changed its page format; please open an issue.") from exc
    if missing:
        hint = "Check the link, and make sure the playlist is public." if kind == "playlist" else "Check the link."
        raise PlaylistError(f"Couldn't find that Spotify {kind}. {hint}")
    tracks = [
        Track(
            title=item.get("title", "").strip(),
            artists=split_artists(item.get("subtitle", "").replace("\xa0", " ")),
            duration=(item.get("duration") or 0) // 1000 or None,
        )
        for item in entity.get("trackList") or []
        if item.get("title")
    ]
    if not tracks:
        raise PlaylistError("The Spotify playlist is empty.")
    return Playlist(name=entity.get("name") or entity.get("title") or "Spotify playlist", source="Spotify", tracks=tracks)


def _http_get(url: str) -> str:
    import requests

    max_bytes = 10 * 1024 * 1024  # a playlist page is ~100 KB; refuse anything absurdly large
    with requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"},
                      timeout=20, stream=True) as response:
        response.raise_for_status()
        body = b""
        for chunk in response.iter_content(64 * 1024):
            body += chunk
            if len(body) > max_bytes:
                raise PlaylistError("Spotify sent an unexpectedly large page.")
        return body.decode(response.encoding or "utf-8", errors="replace")


def playlist_id(url: str) -> str | None:
    """The ``list=`` id of a YouTube playlist link (handy for caching)."""
    return (parse_qs(urlparse(url).query).get("list") or [None])[0]

