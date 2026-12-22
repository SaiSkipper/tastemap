"""Where "songs like this one" come from.

``Recommender`` only needs something with ``similar_to(track, limit)``. The real
one asks YouTube Music for the song's radio; tests use a dictionary.
"""

from __future__ import annotations

from typing import Protocol

from .models import Track
from .titles import clean_song


class SimilarSource(Protocol):
    def similar_to(self, track: Track, limit: int) -> list[Track]:
        """Songs similar to ``track``, most similar first. Return [] when unknown; never raise."""
        ...


class YouTubeMusicSimilar:
    """Uses YouTube Music's song radio (the same list the app plays after a song). No login needed."""

    def __init__(self, client=None) -> None:
        if client is None:
            from ytmusicapi import YTMusic

            client = YTMusic()
        self._client = client

    def similar_to(self, track: Track, limit: int) -> list[Track]:
        try:
            video_id = track.video_id or self._find(track)
            if not video_id:
                return []
            radio = self._client.get_watch_playlist(videoId=video_id, limit=limit + 1)
        except Exception:  # network hiccup or a song YouTube Music doesn't know
            return []
        result = []
        for item in radio.get("tracks", []):
            if not item.get("videoId") or item["videoId"] == video_id:
                continue
            artists = tuple(a["name"] for a in item.get("artists") or [] if a.get("name"))
            result.append(
                Track(
                    # Music videos in the radio keep their YouTube title ("Artist - Song | ...").
                    title=clean_song(item.get("title") or "", artists),
                    artists=artists,
                    video_id=item["videoId"],
                    duration=_seconds(item.get("length")),
                )
            )
        return result[:limit]

    def _find(self, track: Track) -> str | None:
        """Spotify songs have no YouTube id: look the song up by artist and title."""
        hits = self._client.search(f"{track.artist} {track.title}", filter="songs", limit=1)
        return hits[0].get("videoId") if hits else None


def _seconds(length: str | None) -> int | None:
    if not length:
        return None
    total = 0
    for part in length.split(":"):
        if not part.isdigit():
            return None
        total = total * 60 + int(part)
    return total
