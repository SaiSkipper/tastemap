"""Turn messy YouTube video titles into (artists, song).

YouTube titles look like "Becky G - POR EL CONTRARIO (Performance Video) ft. Ángela Aguilar"
and channels like "DuaLipaVEVO" or "Adele - Topic". This module cleans them up.
"""

from __future__ import annotations

import re

# Bracketed parts that describe the video, not the song.
_NOISE = re.compile(
    r"\s*[\(\[\{【]([^\)\]\}】]*?\b(official|video|audio|lyric|lyrics|visuali[sz]er|music video|mv|hd|hq|4k|"
    r"remaster(ed)?|explicit|clean|performance|live session|letra|video oficial|clip officiel)\b[^\)\]\}】]*)[\)\]\}】]",
    re.IGNORECASE,
)
_FEAT = re.compile(r"\s*[\(\[]?\s*\b(?:ft|feat|featuring)\.?\s+([^\)\]]+?)[\)\]]?\s*$", re.IGNORECASE)
_SPLIT_ARTISTS = re.compile(r"\s*(?:,|&|\bx\b|\band\b|\bwith\b|،)\s*", re.IGNORECASE)
_DASHES = (" - ", " – ", " — ", " | ")


def clean_channel(channel: str | None) -> str | None:
    """'Adele - Topic' -> 'Adele', 'DuaLipaVEVO' -> 'DuaLipa', 'Drake Official' -> 'Drake'."""
    if not channel:
        return None
    name = re.sub(r"\s*-\s*Topic$", "", channel.strip())
    name = re.sub(r"VEVO$", "", name).strip()
    name = re.sub(r"\s+(official|music|tv)$", "", name, flags=re.IGNORECASE).strip()
    return name or None


def split_artists(text: str) -> tuple[str, ...]:
    return tuple(a.strip() for a in _SPLIT_ARTISTS.split(text) if a.strip())


def parse_title(title: str, channel: str | None = None) -> tuple[tuple[str, ...], str]:
    """Return ``(artists, song)`` from a YouTube title and its channel name."""
    text = _NOISE.sub("", title).strip()
    featured: tuple[str, ...] = ()

    for dash in _DASHES:
        if dash in text:
            left, right = text.split(dash, 1)
            right = _NOISE.sub("", right).strip()
            feat = _FEAT.search(right)
            if feat:
                featured = split_artists(feat.group(1))
                right = right[: feat.start()].strip()
            left_feat = _FEAT.search(left)
            if left_feat:
                featured = split_artists(left_feat.group(1)) + featured
                left = left[: left_feat.start()].strip()
            artists = split_artists(left)
            song = right.strip(" -\"'“”")
            # "Song - Artist" order exists too: trust the channel when it matches the right side.
            ch = clean_channel(channel)
            if ch and ch.lower() in right.lower() and ch.lower() not in left.lower():
                artists, song = split_artists(right), left.strip(" -\"'“”")
            return _dedupe(artists + featured), song or title

    feat = _FEAT.search(text)
    if feat:
        featured = split_artists(feat.group(1))
        text = text[: feat.start()].strip()
    ch = clean_channel(channel)
    return _dedupe(((ch,) if ch else ()) + featured), text.strip(" -\"'“”") or title


def _dedupe(names: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    out = []
    for name in names:
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return tuple(out)
