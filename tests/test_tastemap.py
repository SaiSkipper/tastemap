import json

import pytest

from tastemap.models import Track, normalize
from tastemap.recommender import build_profile, pick_seeds, play_all_url, recommend
from tastemap.similar import YouTubeMusicSimilar, _seconds
from tastemap.sources import PlaylistError, read_playlist
from tastemap.titles import clean_channel, parse_title


# ------------------------------------------------------------------ titles
@pytest.mark.parametrize(
    "title, channel, artists, song",
    [
        ("Daft Punk - Get Lucky (Official Video) ft. Pharrell Williams", "DaftPunkVEVO",
         ("Daft Punk", "Pharrell Williams"), "Get Lucky"),
        ("Becky G - POR EL CONTRARIO (Performance Video) ft. Ángela Aguilar, Leonardo Aguilar", "Becky G",
         ("Becky G", "Ángela Aguilar", "Leonardo Aguilar"), "POR EL CONTRARIO"),
        ("Arcángel - FN8 ( Video Lyric )", "Arcangel", ("Arcángel",), "FN8"),
        ("Bad Guy", "Billie Eilish - Topic", ("Billie Eilish",), "Bad Guy"),
        ("Calvin Harris & Dua Lipa - One Kiss [Official Audio]", None, ("Calvin Harris", "Dua Lipa"), "One Kiss"),
        ("Blinding Lights - The Weeknd", "The Weeknd", ("The Weeknd",), "Blinding Lights"),
        ("عمرو دياب - تملي معاك (Official Music Video)", "Amr Diab", ("عمرو دياب",), "تملي معاك"),
    ],
)
def test_parse_title(title, channel, artists, song):
    assert parse_title(title, channel) == (artists, song)


def test_clean_channel():
    assert clean_channel("Adele - Topic") == "Adele"
    assert clean_channel("DuaLipaVEVO") == "DuaLipa"
    assert clean_channel("Drake Official") == "Drake"
    assert clean_channel(None) is None


def test_normalize_and_track_key():
    assert normalize("Beyoncé!") == "beyonce"
    a = Track("Get Lucky (Radio Edit)", ("Daft Punk",))
    b = Track("get lucky", ("DAFT PUNK", "Pharrell"))
    assert a.key == b.key


def test_seconds():
    assert _seconds("3:05") == 185 and _seconds("1:02:03") == 3723 and _seconds(None) is None


# ------------------------------------------------------------------ sources
def test_youtube_playlist_is_parsed():
    def fake(url):
        return {"title": "Road trip", "entries": [
            {"id": "a1", "title": "Adele - Hello (Official Music Video)", "channel": "AdeleVEVO", "duration": 367},
            {"id": "x", "title": "[Private video]"},
            None,
        ]}
    pl = read_playlist("https://www.youtube.com/playlist?list=PL1", fetch_youtube=fake)
    assert pl.name == "Road trip" and pl.source == "YouTube"
    assert pl.tracks == [Track("Hello", ("Adele",), "a1", 367)]


def test_youtube_single_video_is_rejected():
    with pytest.raises(PlaylistError, match="single video"):
        read_playlist("https://youtu.be/abc", fetch_youtube=lambda u: {})


def test_spotify_playlist_is_parsed_from_embed():
    payload = {"props": {"pageProps": {"state": {"data": {"entity": {
        "name": "Chill", "trackList": [{"title": "Housewife", "subtitle": "Tate McRae", "duration": 208810},
                                       {"title": "Duo", "subtitle": "A,\xa0B", "duration": 1000}]}}}}}}
    html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script>'
    seen = []
    pl = read_playlist("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=x",
                       fetch_html=lambda u: seen.append(u) or html)
    assert seen == ["https://open.spotify.com/embed/playlist/37i9dQZF1DXcBWIGoYBM5M"]
    assert pl.name == "Chill" and pl.tracks[0] == Track("Housewife", ("Tate McRae",), None, 208)
    assert pl.tracks[1].artists == ("A", "B")


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/list",
        "https://evilyoutube.com/playlist?list=PL1",  # look-alike domains
        "https://youtube.com.evil.net/playlist?list=PL1",
        "https://youtube.com@evil.net/playlist?list=PL1",  # user-info trick
        "https://notspotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M",
        "file:///C:/secret.txt?list=1",
        "ftp://youtube.com/playlist?list=PL1",
    ],
)
def test_untrusted_links_are_refused_before_any_network_call(url):
    def boom(_url):
        raise AssertionError("must not fetch")

    with pytest.raises(PlaylistError):
        read_playlist(url, fetch_youtube=boom, fetch_html=boom)


# ------------------------------------------------------------------ recommender
class FakeSimilar:
    def __init__(self, table):
        self.table = table
        self.asked = []

    def similar_to(self, track, limit):
        self.asked.append(track.title)
        return self.table.get(track.title, [])[:limit]


def t(title, artist, vid=None):
    return Track(title, (artist,), vid)


PLAYLIST = [t("A1", "Alpha", "a1"), t("A2", "Alpha", "a2"), t("A3", "Alpha", "a3"), t("B1", "Beta", "b1"),
            t("C1", "Gamma", "c1")]


def test_profile():
    profile = build_profile(PLAYLIST)
    assert profile.top_artists[0] == ("Alpha", 3)
    assert profile.track_count == 5 and profile.artist_count == 3
    assert profile.variety == pytest.approx(0.6)


def test_seeds_cover_every_artist_first():
    assert [s.title for s in pick_seeds(PLAYLIST, 3)] == ["A1", "B1", "C1"]
    assert [s.title for s in pick_seeds(PLAYLIST, 4)] == ["A1", "B1", "C1", "A2"]
    assert len(pick_seeds(PLAYLIST, 99)) == 5


def test_recommend_scores_skip_known_songs_and_explain():
    source = FakeSimilar({
        "A1": [t("A2", "Alpha", "a2"), t("New hit", "Delta", "n1"), t("Deep cut", "Alpha", "a9")],
        "B1": [t("New hit", "Delta", "n1"), t("Other", "Epsilon", "o1")],
    })
    picks = recommend(PLAYLIST, source, count=10, seeds=2, discovery=0.5)
    titles = [p.track.title for p in picks]
    assert "A2" not in titles  # already in the playlist
    assert titles[0] == "New hit"  # suggested by two seeds
    assert picks[0].because == ("A1", "B1")


def test_discovery_changes_order():
    source = FakeSimilar({"A1": [t("Known artist song", "Alpha", "k1"), t("New artist song", "Zeta", "z1")]})
    familiar = recommend(PLAYLIST, source, seeds=1, discovery=0.0)
    adventurous = recommend(PLAYLIST, source, seeds=1, discovery=1.0)
    assert familiar[0].track.title == "Known artist song"
    assert adventurous[0].track.title == "New artist song"


def test_max_two_per_artist_and_count():
    source = FakeSimilar({"A1": [t(f"S{i}", "Same", f"s{i}") for i in range(5)] + [t("X", "Other", "x")]})
    picks = recommend(PLAYLIST, source, seeds=1, count=3)
    assert [p.track.title for p in picks] == ["S0", "S1", "X"]


def test_empty_playlist():
    assert recommend([], FakeSimilar({})) == []


def test_play_all_url():
    picks = recommend(PLAYLIST, FakeSimilar({"A1": [t("N", "Z", "n1"), t("M", "Y", "m1")]}), seeds=1)
    assert play_all_url(picks) == "https://www.youtube.com/watch_videos?video_ids=n1,m1"


# ------------------------------------------------------------------ output safety
def test_csv_export_neutralises_formulas(tmp_path):
    from tastemap.cli import _export, csv_safe
    from tastemap.models import Recommendation

    assert csv_safe("=HYPERLINK(\"http://evil\")") == "'=HYPERLINK(\"http://evil\")"
    assert csv_safe("+1") == "'+1" and csv_safe("@SUM(A1)") == "'@SUM(A1)" and csv_safe("Normal") == "Normal"
    assert csv_safe(1.5) == 1.5

    picks = [Recommendation(Track("=cmd|' /C calc'!A0", ("-evil",), "v1"), 1.0, ("seed",))]
    out = tmp_path / "picks.csv"
    _export(picks, out)
    text = out.read_text(encoding="utf-8-sig")
    assert "'=cmd" in text and "'-evil" in text


def test_titles_cannot_inject_terminal_markup():
    from rich.console import Console

    from tastemap import cli
    from tastemap.models import Recommendation

    evil = "[link=https://evil.example]Free song[/link]"
    original = cli.console
    cli.console = Console(record=True, width=200, force_terminal=True)
    try:
        cli._print_picks([Recommendation(Track(evil, (evil,), "v1"), 1.0, (evil,))])
        output = cli.console.export_text()
        html = cli.console.export_html()
    finally:
        cli.console = original
    assert "[link=https://evil.example]" in output  # shown literally, not turned into a hidden link
    assert "evil.example\"" not in html and "href=\"https://evil.example" not in html


# ------------------------------------------------------------------ YouTube Music adapter
class FakeYTMusic:
    def search(self, query, filter, limit):
        return [{"videoId": "found"}] if "Adele" in query else []

    def get_watch_playlist(self, videoId, limit):
        return {"tracks": [{"videoId": videoId, "title": "self"},
                           {"videoId": "r1", "title": "Rolling", "artists": [{"name": "Adele"}], "length": "3:48"}]}


def test_youtube_music_adapter_looks_up_spotify_songs():
    source = YouTubeMusicSimilar(client=FakeYTMusic())
    result = source.similar_to(Track("Hello", ("Adele",)), 10)
    assert result == [Track("Rolling", ("Adele",), "r1", 228)]
    assert source.similar_to(Track("Unknown", ("Nobody",)), 10) == []
