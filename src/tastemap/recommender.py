"""Learn a taste from a playlist and suggest new songs.

    profile = build_profile(playlist.tracks)
    picks = recommend(playlist.tracks, YouTubeMusicSimilar(), count=20, discovery=0.5)

How ``recommend`` works:
1. Pick *seed* songs that cover the playlist: favourite artists first, one song each, round-robin.
2. Ask the similar-songs source for songs like each seed.
3. Score every candidate: earlier in a seed's list = more similar; found by several seeds = stronger.
4. ``discovery`` shifts the balance between artists you already like (0) and new artists (1).
5. Drop songs already in the playlist and keep at most two songs per artist, so the list stays varied.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .models import Recommendation, Track, normalize
from .similar import SimilarSource


@dataclass(frozen=True)
class TasteProfile:
    track_count: int
    artist_count: int  # everyone who sings, featured guests included
    lead_artist_count: int  # different first-named artists
    top_artists: list[tuple[str, int]]  # (artist, songs in the playlist), most first
    average_duration: int | None  # seconds

    @property
    def variety(self) -> float:
        """0 = every song by one artist, 1 = every song by a different artist.

        Counts each song's lead artist only: a playlist full of "feat." songs has more
        artists than songs, which would otherwise read as more than 100%.
        """
        if self.track_count < 2:
            return 0.0
        return (self.lead_artist_count - 1) / (self.track_count - 1)


def build_profile(tracks: list[Track], top: int = 10) -> TasteProfile:
    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    for track in tracks:
        for artist in track.artists:
            key = normalize(artist)
            counts[key] += 1
            names.setdefault(key, artist)
    leads = {normalize(t.artists[0]) if t.artists else "" for t in tracks}  # "" = artist unknown
    durations = [t.duration for t in tracks if t.duration]
    return TasteProfile(
        track_count=len(tracks),
        artist_count=len(counts),
        lead_artist_count=len(leads),
        top_artists=[(names[k], n) for k, n in counts.most_common(top)],
        average_duration=round(sum(durations) / len(durations)) if durations else None,
    )


def pick_seeds(tracks: list[Track], count: int) -> list[Track]:
    """One song per artist, most-loved artists first, wrapping around until ``count`` seeds."""
    by_artist: dict[str, list[Track]] = defaultdict(list)
    for track in tracks:
        by_artist[normalize(track.artists[0]) if track.artists else ""].append(track)
    order = sorted(by_artist, key=lambda a: -len(by_artist[a]))
    seeds: list[Track] = []
    round_ = 0
    while len(seeds) < min(count, len(tracks)):
        for artist in order:
            songs = by_artist[artist]
            if round_ < len(songs):
                seeds.append(songs[round_])
                if len(seeds) == count:
                    break
        round_ += 1
    return seeds


def recommend(
    tracks: list[Track],
    source: SimilarSource,
    count: int = 20,
    discovery: float = 0.5,
    seeds: int = 15,
    per_seed: int = 25,
    max_per_artist: int = 2,
    on_seed_done: Callable[[Track], None] | None = None,
) -> list[Recommendation]:
    if not tracks:
        return []
    discovery = min(max(discovery, 0.0), 1.0)
    known_artists = {normalize(a) for t in tracks for a in t.artists}
    in_playlist = {t.key for t in tracks} | {t.video_id for t in tracks if t.video_id}
    seed_tracks = pick_seeds(tracks, seeds)

    def fetch(seed: Track) -> list[Track]:
        result = source.similar_to(seed, per_seed)
        if on_seed_done:
            on_seed_done(seed)
        return result

    with ThreadPoolExecutor(max_workers=6) as pool:
        lists = list(pool.map(fetch, seed_tracks))

    scores: dict[str, float] = defaultdict(float)
    best: dict[str, Track] = {}
    reasons: dict[str, list[str]] = defaultdict(list)
    for seed, similar in zip(seed_tracks, lists, strict=True):
        for rank, candidate in enumerate(similar):
            if candidate.key in in_playlist or (candidate.video_id and candidate.video_id in in_playlist):
                continue
            familiar = any(normalize(a) in known_artists for a in candidate.artists)
            weight = (2.0 - discovery) if familiar else (1.0 + discovery)
            scores[candidate.key] += weight / (1 + 0.12 * rank)
            best.setdefault(candidate.key, candidate)
            if seed.title not in reasons[candidate.key]:
                reasons[candidate.key].append(seed.title)

    ranked = sorted(scores, key=lambda k: (-scores[k], k))
    picks: list[Recommendation] = []
    per_artist: Counter[str] = Counter()
    for key in ranked:
        track = best[key]
        main = normalize(track.artists[0]) if track.artists else key
        if per_artist[main] >= max_per_artist:
            continue
        per_artist[main] += 1
        picks.append(Recommendation(track=track, score=round(scores[key], 3), because=tuple(reasons[key][:3])))
        if len(picks) == count:
            break
    return picks


def play_all_url(recommendations: list[Recommendation]) -> str | None:
    """A YouTube link that plays every pick as a temporary playlist (YouTube allows up to 50)."""
    ids = [r.track.video_id for r in recommendations if r.track.video_id][:50]
    return "https://www.youtube.com/watch_videos?video_ids=" + ",".join(ids) if ids else None
