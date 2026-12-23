"""Record a real TasteMap run as an SVG image for the README.

    python scripts/demo_svg.py <playlist link>
"""

import sys
from contextlib import nullcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rich.console import Console  # noqa: E402
from rich.progress import Progress  # noqa: E402

from tastemap import cli  # noqa: E402

url = sys.argv[1] if len(sys.argv) > 1 else "https://open.spotify.com/playlist/37i9dQZF1DX4WYpdgoIcn6"
cli.console = Console(record=True, width=112, force_terminal=True)
# A picture can't spin: without this, every frame of the two spinners is recorded as text.
cli.console.status = lambda *args, **kwargs: nullcontext()
cli.Progress = lambda *args, **kwargs: Progress(*args, **kwargs, disable=True)
cli.main(playlist=url, count=12, discovery=0.5, seeds=15, export=None, profile_only=False, version=False)
out = Path(__file__).resolve().parents[1] / "docs" / "demo.svg"
out.parent.mkdir(exist_ok=True)
cli.console.save_svg(str(out), title="tastemap")
print("saved", out)
