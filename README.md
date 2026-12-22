<div align="center">

# TasteMap 🎧

**Paste a YouTube or Spotify playlist. Get songs you'll probably like — and why.**

[![CI](https://github.com/SaiSkipper/tastemap/actions/workflows/ci.yml/badge.svg)](https://github.com/SaiSkipper/tastemap/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-8b6cff)

![TasteMap reading a playlist and suggesting songs](docs/demo.svg)

</div>

## What it does

1. **Reads your playlist** — YouTube, YouTube Music or Spotify. No account, no API keys.
2. **Builds your taste profile** — favourite artists, how varied your taste is, average song length.
3. **Suggests new songs** — with the songs from *your* playlist that led to each pick, a match score,
   and one link that plays them all.

```bash
tastemap "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
tastemap "https://www.youtube.com/playlist?list=..." --count 30 --discovery 0.8
tastemap "<link>" --export picks.csv        # or picks.json
tastemap "<link>" --profile                 # only the taste profile
```

`--discovery` goes from `0` (more from artists you already like) to `1` (mostly new artists).

## Install

```bash
git clone https://github.com/SaiSkipper/tastemap.git
cd tastemap
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
tastemap --help                 # or: python -m tastemap --help
```

## How the recommendations work

```mermaid
flowchart LR
    L["Playlist link"] --> R["read_playlist()<br/>YouTube · Spotify"]
    R --> P["build_profile()<br/>top artists, variety"]
    R --> S["pick_seeds()<br/>one song per artist,<br/>favourites first"]
    S --> Q{{"SimilarSource seam"}}
    Q --> Y["YouTube Music radio"]
    Q -.-> F["dict (tests)"]
    Y --> C["recommend()<br/>score · dedupe · diversify"]
```

1. **Seeds.** Instead of using every song, TasteMap picks up to 15 *seeds* round-robin across artists,
   most-loved first, so one artist with 30 songs can't drown out the rest of your taste.
2. **Candidates.** For each seed it asks YouTube Music for that song's radio (seeds run in parallel).
3. **Scoring.** A candidate earns `weight / (1 + 0.12 × rank)` from every seed that suggested it, so songs
   that several of your songs point to rise to the top. `weight` is shaped by `--discovery`: familiar
   artists get `2 − d`, new artists `1 + d`.
4. **Clean-up.** Songs already in the playlist are removed (matched on normalised artist + title, so
   "Get Lucky (Radio Edit)" = "get lucky"), and each artist appears at most twice.

YouTube titles are messy (`Becky G - POR EL CONTRARIO (Performance Video) ft. Ángela Aguilar`), so
[`titles.py`](src/tastemap/titles.py) parses them into artists and song — including "Song - Artist"
order, `VEVO` / `- Topic` channels, titles that say everything twice in two languages
(`Amjad Jomaa - Hawa (Official Music Video) | أمجد جمعة - هوى` → Amjad Jomaa, "Hawa") and K-pop's
`KATSEYE (캣츠아이) 'Hootie Frutti' Official MV`. It was checked against 400 real titles from four playlists.

```
src/tastemap/
├── sources.py       # read_playlist(): YouTube via yt-dlp, Spotify via its public embed page
├── titles.py        # "Artist - Song (Official Video) ft. X" -> (artists, song)
├── similar.py       # SimilarSource seam + YouTube Music adapter
├── recommender.py   # build_profile(), pick_seeds(), recommend()
├── models.py        # Track, Playlist, Recommendation
└── cli.py           # Typer + Rich command line
```

## Tests

Every network call is passed in, so the whole test suite runs offline in well under a second.

```bash
pytest
ruff check .
```

## Limits

- Spotify's embed page lists the first 50–100 songs of a playlist; that is plenty to learn a taste.
- Suggestions come from YouTube Music, so very new or very local songs may be missing.

## Roadmap

- [ ] Web version (FastAPI + a small front end)
- [ ] Mood filter (energetic / calm) from audio features
- [ ] Save picks straight into a new YouTube playlist (OAuth)

## License

MIT — see [LICENSE](LICENSE).
