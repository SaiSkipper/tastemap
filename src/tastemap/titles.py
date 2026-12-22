"""Turn messy YouTube video titles into (artists, song).

YouTube titles look like "Becky G - POR EL CONTRARIO (Performance Video) ft. Ángela Aguilar"
and channels like "DuaLipaVEVO" or "Adele - Topic". Arabic videos often say everything
twice, "Amjad Jomaa - Hawa (Official Music Video) | أمجد جمعة - هوى", and add the year
between pipes. This module cleans them up.
"""

from __future__ import annotations

import re

# Bracketed parts that describe the video, not the song.
_NOISE = re.compile(
    r"\s*[\(\[\{【]([^\)\]\}】]*?\b(official|video|audio|lyric|lyrics|visuali[sz]er|music video|mv|hd|hq|4k|"
    r"remaster(ed)?|explicit|clean|performance|live session|letra|video oficial|clip officiel|exclusive|"
    r"فيديو|كليب|كلمات|حصريا|الرسمي|النسخة|مسلسل|فيلم)\b[^\)\]\}】]*)[\)\]\}】]"
    r"|\s*[\(\[]\s*(?:19|20)\d\d\s*[\)\]]",  # just a year: "(2026)"
    re.IGNORECASE,
)
# "Exclusive 2025" said outright, without brackets.
_EXCLUSIVE = re.compile(r"\s*(?<!\w)(?:حصرياً|حصريا|exclusive)(?!\w)(?:\s+(?:19|20)\d\d)?", re.IGNORECASE)
# A whole "| ... |" part that is only about the video: "Official Music Video - 2026", "2025".
_NOISE_WORD = re.compile(
    r"(?<!\w)(?:official|music|video|lyrics?|visuali[sz]er|audio|clip|hd|hq|4k|mv|m/v|exclusive|(?:19|20)\d\d|"
    r"فيديو|كليب|كلمات|حصرياً|حصريا|الرسمي)(?!\w)",
    re.IGNORECASE,
)
# K-pop labels' channels: "KATSEYE (캣츠아이) 'Hootie Frutti' Official MV".
_QUOTED = re.compile(r"^(?P<artist>[^'‘’\"“”]+?)\s+['‘\"“](?P<song>[^'‘’\"“”]+)['’\"”]\s*(?P<rest>.*)$")
# No leading \s* here: "\s*...\s*" before a word lets a title of spaces backtrack for minutes.
_FEAT = re.compile(r"(?:[\(\[]\s*|(?<!\w))(?:ft|feat|featuring)\.?\s+([^\)\]]+?)[\)\]]?\s*$", re.IGNORECASE)
_FEAT_BRACKET = re.compile(r"\s*[\(\[]\s*(?:ft|feat|featuring)\.?\s+([^\)\]]+)[\)\]]", re.IGNORECASE)
_SPLIT_ARTISTS = re.compile(r"\s*(?:,|&|\bx\b|\band\b|\bwith\b|،)\s*|\s+و\s+|\s+(?=@)", re.IGNORECASE)
_DASH = re.compile(r"\s+[-–—]\s+")
_HASHTAGS = re.compile(r"\s#(?!\d).*$")  # "#exclusive #valentines" at the end
# Direction marks and zero-width spaces that come with mixed Arabic/Latin text.
_INVISIBLE = re.compile(r"[​-‏‪-‮⁦-⁩﻿]")
# YouTube titles are at most 100 characters; reading no more than this keeps a crafted
# title from making the patterns above do a lot of work.
_MAX_LENGTH = 300


def clean_channel(channel: str | None) -> str | None:
    """'Adele - Topic' -> 'Adele', 'DuaLipaVEVO' -> 'DuaLipa', 'Al Shami - الشامي' -> 'Al Shami'."""
    if not channel:
        return None
    name = re.sub(r"\s*-\s*Topic$", "", _INVISIBLE.sub("", channel[:_MAX_LENGTH]).strip())
    name = _one_script(name)
    name = re.sub(r"VEVO$", "", name).strip()
    name = re.sub(r"\s+(official|music|tv)$", "", name, flags=re.IGNORECASE).strip()
    return name or None


def split_artists(text: str) -> tuple[str, ...]:
    return tuple(a.strip().lstrip("@") for a in _SPLIT_ARTISTS.split(text) if a.strip().lstrip("@"))


def parse_title(title: str, channel: str | None = None) -> tuple[tuple[str, ...], str]:
    """Return ``(artists, song)`` from a YouTube title and its channel name."""
    title = title[:_MAX_LENGTH]
    text, featured = _tidy(title)
    ch = clean_channel(channel)
    parts = _parts(text)
    if not parts:
        return ((ch,) if ch else ()), title

    pair = next((_DASH.split(p, 1) for p in parts if _DASH.search(p)), None)
    if pair is None and len(parts) >= 2:  # "Artist | Song"
        pair = parts[:2]
    quoted = _QUOTED.match(parts[0]) if pair is None else None
    # Only with video words after the quotes (or in brackets): 'He Said "Hello"' is a song name.
    about_video = _is_noise(quoted["rest"]) if quoted and quoted["rest"] else _NOISE.search(title) is not None
    if quoted and about_video:
        artist = re.sub(r"\s*\([^)]*\)", "", quoted["artist"])  # drop the name in Korean/Japanese
        return _dedupe(split_artists(artist) + featured), quoted["song"].strip()
    if pair is None:
        song, feat = _song(parts[0])
        return _dedupe(((ch,) if ch else ()) + feat + featured), song or title

    left, right = pair
    # "Song - Artist" order exists too: trust the channel when it matches the right side.
    if ch and ch.lower() in right.lower() and ch.lower() not in left.lower():
        left, right = _DASH.split(right, 1)[0], left
    left_feat = _FEAT.search(left)
    if left_feat:
        featured = split_artists(left_feat.group(1)) + featured
        left = left[: left_feat.start()]
    song, right_feat = _song(right)
    return _dedupe(split_artists(left) + right_feat + featured), song or title


def clean_song(title: str, artists: tuple[str, ...] = ()) -> str:
    """Tidy a song title whose artists are already known (YouTube Music gives them apart).

    Removes what ``parse_title`` removes, plus an "Artist - " in front when it names one of
    ``artists``. Any other dash stays: "Hello - Live at the NRJ Awards".
    """
    title = title[:_MAX_LENGTH]
    text, _ = _tidy(title)
    parts = _parts(text)
    if not parts:
        return title
    part = parts[0]
    pair = _DASH.split(part, 1)
    known = {a.lower() for a in artists}
    if len(pair) == 2 and any(a.lower() in known for a in split_artists(pair[0])):
        part = pair[1]
    song, _ = _song(part)
    return song or title


def _tidy(title: str) -> tuple[str, tuple[str, ...]]:
    """Drop invisible marks and bracketed video notes; pull out "(feat. X)" from anywhere."""
    text = _INVISIBLE.sub("", title)
    featured: tuple[str, ...] = ()
    for match in _FEAT_BRACKET.finditer(text):
        featured += split_artists(match.group(1))
    text = _FEAT_BRACKET.sub("", text)
    return _NOISE.sub("", text).strip(), featured


def _parts(text: str) -> list[str]:
    """The "|"-separated parts that say something, each without its " / translation"."""
    parts = []
    for part in re.split(r"\s*\|\s*", text):
        part = re.split(r"\s+/\s+", part, maxsplit=1)[0].strip(" /|-–—")
        if part and not _is_noise(part):
            parts.append(part)
    return parts


def _is_noise(text: str) -> bool:
    """Only says "Official Music Video 2026" or the like."""
    return not re.sub(r"[\W_]+", "", _NOISE_WORD.sub("", text))


def _song(text: str) -> tuple[str, tuple[str, ...]]:
    """The song name from the song side of a title, and any "ft. X" at its end."""
    song = _one_script(_HASHTAGS.sub("", text))
    featured: tuple[str, ...] = ()
    feat = _FEAT.search(song)
    if feat:
        featured = split_artists(feat.group(1))
        song = song[: feat.start()]
    without = _EXCLUSIVE.sub("", song)
    song = re.sub(r"\s+", " ", without if without.strip() else song).strip(" -–—|/")
    quoted = re.match(r"[\"“‘'](?P<song>[^\"“”‘’']*[^\s\"“”‘’'])[\"”’']\s+\S", song)
    if quoted:  # '"PINKY UP" MV (Choreography Ver.)' -> 'PINKY UP'
        song = quoted["song"]
    elif len(song) > 2 and song[0] in "\"'“‘" and song[-1] in "\"'”’":  # '"Hello"' -> 'Hello'
        song = song[1:-1].strip()
    return song, featured


def _is_arabic(ch: str) -> bool:
    return any(lo <= ch <= hi for lo, hi in (
        ("؀", "ۿ"), ("ݐ", "ݿ"), ("ࢠ", "ࣿ"), ("ﭐ", "﷿"), ("ﹰ", "ﻼ"),
    ))


def _one_script(text: str) -> str:
    """Keep the text up to where it switches between Arabic and Latin letters.

    "Tata Tata كايروكي - تاتا تاتا" -> "Tata Tata"; "Ya Zain (يا زين)" -> "Ya Zain".
    """
    first: bool | None = None
    for i, ch in enumerate(text):
        if not ch.isalpha():
            continue
        if first is None:
            first = _is_arabic(ch)
        elif _is_arabic(ch) != first:
            head = re.sub(r"\s[Il|]\s*$", "", text[:i])  # "El Hob Gany I تووليت": a letter I used as a divider
            head = head.rstrip(" -–—|/:([{")
            while len(head) > 1 and head[-1] in "\"'“‘" and head[-2].isspace():  # a quote left open
                head = head[:-1].rstrip(" -–—|/:([{")
            return head
    return text


def _dedupe(names: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    out = []
    for name in names:
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return tuple(out)
