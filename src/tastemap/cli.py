"""Command line:  tastemap <playlist link> [--count 20] [--discovery 0.5] [--export picks.csv]"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.style import Style
from rich.table import Table
from rich.text import Text

from . import __version__
from .models import Recommendation
from .recommender import TasteProfile, build_profile, play_all_url, recommend
from .similar import YouTubeMusicSimilar
from .sources import PlaylistError, read_playlist

app = typer.Typer(add_completion=False, help="Learn your music taste from a playlist and get new songs you'll like.")
console = Console()

ACCENT = "#8b6cff"


@app.command()
def main(
    playlist: str | None = typer.Argument(None, help="A YouTube, YouTube Music or Spotify playlist link."),
    count: int = typer.Option(20, "--count", "-n", min=1, max=100, help="How many songs to suggest."),
    discovery: float = typer.Option(
        0.5, "--discovery", "-d", min=0.0, max=1.0,
        help="0 = more from artists you know, 1 = mostly new artists.",
    ),
    seeds: int = typer.Option(15, "--seeds", min=1, max=50, help="How many of your songs to learn from."),
    export: Path | None = typer.Option(None, "--export", "-o", help="Save the picks to a .csv or .json file."),
    profile_only: bool = typer.Option(False, "--profile", help="Only show your taste profile."),
    version: bool = typer.Option(False, "--version", help="Show the version and exit.", is_eager=True),
) -> None:
    if version:
        console.print(f"tastemap {__version__}")
        raise typer.Exit()
    if not playlist:
        console.print("Give me a playlist link, e.g.  [bold]tastemap \"https://open.spotify.com/playlist/...\"[/]")
        raise typer.Exit(2)

    with console.status("Reading playlist…", spinner="dots"):
        try:
            pl = read_playlist(playlist)
        except PlaylistError as exc:
            console.print(f"[bold red]✗[/] {escape(str(exc))}")
            raise typer.Exit(1) from None

    profile = build_profile(pl.tracks)
    console.print()
    console.print(Panel.fit(
        f"[bold]{escape(pl.name)}[/]\n[dim]{pl.source} · {profile.track_count} songs · {profile.artist_count} artists[/]",
        border_style=ACCENT, title="[bold]TasteMap[/]", title_align="left",
    ))
    _print_profile(profile)
    if profile_only:
        return

    source = YouTubeMusicSimilar()
    with Progress(SpinnerColumn(style=ACCENT), TextColumn("[bold]Listening to your songs[/]"),
                  BarColumn(complete_style=ACCENT), TextColumn("{task.completed}/{task.total}"),
                  console=console, transient=True) as bar:
        task = bar.add_task("seeds", total=min(seeds, len(pl.tracks)))
        picks = recommend(pl.tracks, source, count=count, discovery=discovery, seeds=seeds,
                          on_seed_done=lambda _seed: bar.advance(task))

    if not picks:
        console.print("[yellow]No suggestions found — YouTube Music may be unreachable. Try again later.[/]")
        raise typer.Exit(1)

    _print_picks(picks)
    link = play_all_url(picks)
    if link:
        console.print(f"\n[bold]▶ Play them all:[/] [link={link}]{link}[/link]")
    if export:
        _export(picks, export)
        console.print(f"[green]✓[/] Saved {len(picks)} songs to [bold]{escape(str(export))}[/]")


def _print_profile(profile: TasteProfile) -> None:
    console.print("\n[bold]Your taste[/]")
    if not profile.top_artists:
        return
    width = 28
    top = profile.top_artists[0][1]
    for artist, n in profile.top_artists[:8]:
        bar = "█" * max(1, round(n / top * width))
        console.print(f"  {escape(f'{artist[:24]:<24}')} [{ACCENT}]{bar}[/] [dim]{n}[/]")
    variety = profile.variety
    label = "a bit of everything" if variety > 0.7 else "a few favourite artists" if variety < 0.35 else "balanced"
    extra = f" · average song {profile.average_duration // 60}:{profile.average_duration % 60:02d}" \
        if profile.average_duration else ""
    console.print(f"  [dim]Variety: {variety:.0%} ({label}){extra}[/]")


def _print_picks(picks: list[Recommendation]) -> None:
    table = Table(title="\nSongs you'll probably like", title_justify="left", title_style="bold",
                  border_style="grey30", header_style=f"bold {ACCENT}", expand=True)
    table.add_column("#", justify="right", style="dim", width=3)
    table.add_column("Song", ratio=3)
    table.add_column("Artist", ratio=2)
    table.add_column("Because you like", ratio=3, style="dim")
    table.add_column("Match", justify="right", width=7)
    top = picks[0].score
    for i, pick in enumerate(picks, 1):
        # Titles and names come from the internet: wrap them in Text so Rich never reads
        # them as markup (a title like "[link=https://evil]Song[/link]" stays plain text).
        song = Text(pick.track.title, style=Style(link=pick.track.url) if pick.track.url else "")
        because = Text(", ".join(_short(title) for title in pick.because[:2]))
        table.add_row(str(i), song, Text(pick.track.artist), because, f"{pick.score / top:.0%}")
    console.print(table)


def _short(title: str, limit: int = 26) -> str:
    """'Flower In A Hurricane (feat. ...) [From ...]' -> 'Flower In A Hurricane'."""
    title = re.sub(r"\s*[\(\[].*?[\)\]]", "", title).strip() or title
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


def csv_safe(value: object) -> object:
    """Stop CSV formula injection: a cell starting with = + - @ (or tab/CR) would run as a
    formula in Excel or Google Sheets, so prefix it with a quote to keep it plain text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _export(picks: list[Recommendation], path: Path) -> None:
    rows = [{"title": p.track.title, "artist": p.track.artist, "url": p.track.url or "",
             "score": p.score, "because": " | ".join(p.because)} for p in picks]
    if path.suffix.lower() == ".json":
        path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig so Excel shows Arabic correctly
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k: csv_safe(v) for k, v in row.items()} for row in rows)


if __name__ == "__main__":
    app()
