"""Plain data types used everywhere in TasteMap."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


def normalize(text: str) -> str:
    """Lower-case, strip accents and punctuation: 'Beyoncé!' -> 'beyonce'."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^\w\s]", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


@dataclass(frozen=True)
class Track:
    title: str
    artists: tuple[str, ...]
    video_id: str | None = None  # YouTube / YouTube Music id when known
    duration: int | None = None  # seconds

    @property
    def artist(self) -> str:
        return ", ".join(self.artists) if self.artists else "Unknown artist"

    @property
    def key(self) -> str:
        """Identity that survives different spellings: main artist + song title."""
        main = normalize(self.artists[0]) if self.artists else ""
        title = normalize(re.sub(r"\s*[\(\[].*?[\)\]]", "", self.title)) or normalize(self.title)
        return f"{main}::{title}"

    @property
    def url(self) -> str | None:
        return f"https://music.youtube.com/watch?v={self.video_id}" if self.video_id else None


@dataclass(frozen=True)
class Playlist:
    name: str
    source: str  # "YouTube" or "Spotify"
    tracks: list[Track]


@dataclass(frozen=True)
class Recommendation:
    track: Track
    score: float
    because: tuple[str, ...] = field(default_factory=tuple)  # titles of the seed songs that led here
