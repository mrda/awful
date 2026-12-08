# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Render awful's terminal views to PNG for visual checks (CLAUDE.md guideline 1).

Uses a copy of the local database with default consensus weights, never touches the
network, and writes PNGs (via headless Chrome) to the given directory:

    uv run python scripts/screenshots.py /tmp/awful-shots
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from rich.console import Console
from rich.text import Text
from typer.testing import CliRunner

import awful.cli
from awful.config import default_db_path

VIEWS = {
    "round-upcoming": ["round", "2027", "1"],
    "round-history": ["round", "2021", "6"],
    "engines": ["engines"],
    "engines-explain": ["engines", "explain"],
    "consensus": ["consensus"],
    "ladder-final": ["ladder", "2021"],
    "ladder-round": ["ladder", "2021", "6"],
    "help": ["--help"],
    "missing-round": ["round", "1990", "1"],
}
WIDTHS = {"narrow": 60, "wide": 120}
CHROME = shutil.which("google-chrome") or shutil.which("chromium")


def capture(args: list[str], width: int, db: Path) -> Console:
    console = Console(
        record=True,
        width=width,
        force_terminal=True,
        force_interactive=False,
        highlight=False,
        color_system="truecolor",
    )
    awful.cli.console = console
    awful.cli.err_console = console
    env = {"COLUMNS": str(width), "FORCE_COLOR": "1"}
    result = CliRunner().invoke(awful.cli.app, ["--db", str(db), *args], env=env)
    if not console.export_text(clear=False).strip():
        # typer prints --help through its own console, so replay what it wrote
        console.print(Text.from_ansi(result.output), end="")
    return console


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "awful.db"
        shutil.copy(default_db_path(), db)
        capture(["consensus", "reset"], 80, db)
        for name, args in VIEWS.items():
            for label, width in WIDTHS.items():
                svg = Path(tmp) / f"{name}-{label}.svg"
                capture(args, width, db).save_svg(str(svg), title=f"awful {' '.join(args)}")
                png = out / f"{name}-{label}.png"
                subprocess.run(
                    [
                        CHROME,
                        "--headless",
                        "--disable-gpu",
                        "--hide-scrollbars",
                        f"--screenshot={png}",
                        f"--window-size={width * 9 + 80},1400",
                        svg.as_uri(),
                    ],
                    check=True,
                    capture_output=True,
                )
                subprocess.run(["magick", png, "-trim", "+repage", png], check=True)
                print(png)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/awful-shots"))
