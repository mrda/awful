# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The picture card of a round's tips that goes with a social media post (SPEC R57).

Everything is drawn at twice its size and shrunk, which keeps the curves smooth.
"""

from __future__ import annotations

from functools import cache
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

from awful.roundinfo import TeamInfo, display_name
from awful.teams import colours

if TYPE_CHECKING:
    from awful.social import TippedGame

WIDTH = 1200
SCALE = 2  # drawn this many times larger, then shrunk

# Layout, in pixels of the finished card.
GRASS = 18  # the striped band along the top
HEADER = 270  # down to the first game
ROW, GAP = 100, 10  # each game's panel, and the space between them
FOOTER = 96
SIDE = 50  # margin either side of the panels
BADGE = 58
NAME_X = 104  # where a name starts, from its end of the panel

TOP, BOTTOM = (28, 58, 42), (12, 18, 16)  # the background fades from one to the other
PANEL, PANEL_EDGE = (255, 255, 255, 14), (255, 255, 255, 24)
GRASS_DARK, GRASS_LIGHT = "#3f8f5a", "#6bb384"
WHITE, CREAM, GOLD, DIM = "#ffffff", "#f4f1ea", "#f3b52a", "#a9b3ad"
LOSER_BADGE = 0.55  # how solid the losing team's badge is

_FONTS = Path(__file__).parent / "fonts"
_FOOTBALL = Path(__file__).parent / "football.png"


@cache
def _font(name: str, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(_FONTS / f"{name}.ttf"), size * SCALE)


def draw_card(title: str, games: list[TippedGame]) -> tuple[bytes, int, int]:
    """The card as a PNG, with its width and height. `title` is e.g. "Round 1, 2027"."""
    height = HEADER + len(games) * (ROW + GAP) - GAP + FOOTER
    image = _background(WIDTH * SCALE, height * SCALE)
    draw = ImageDraw.Draw(image, "RGBA")

    def at(*points: float) -> tuple[float, ...]:
        return tuple(p * SCALE for p in points)

    for i in range(WIDTH // 60):
        colour = GRASS_LIGHT if i % 2 else GRASS_DARK
        draw.rectangle(at(i * 60, 0, (i + 1) * 60, GRASS), fill=colour)

    heading = _font("BarlowCondensed-Bold", 92)
    draw.text((70 * SCALE, 142 * SCALE), "Footy Tip Predictions", CREAM, heading, anchor="ls")
    draw.text((70 * SCALE, 228 * SCALE), title, GOLD, heading, anchor="ls")
    ball = _ball(150 * SCALE)
    image.paste(ball, (int((WIDTH - 220) * SCALE), 86 * SCALE), ball)

    for i, game in enumerate(games):
        top = HEADER + i * (ROW + GAP)
        middle = top + ROW / 2
        draw.rounded_rectangle(
            at(SIDE, top, WIDTH - SIDE, top + ROW),
            radius=22 * SCALE,
            fill=PANEL,
            outline=PANEL_EDGE,
            width=SCALE,
        )
        for team, is_home in ((game.home, True), (game.away, False)):
            _team(image, draw, team, middle, is_home=is_home, wins=team == game.winner)
        by, number = _font("BarlowCondensed-Bold", 28), _font("BarlowCondensed-Bold", 54)
        margin = str(game.margin)
        left = WIDTH * SCALE / 2 - (by.getlength("by ") + number.getlength(margin)) / 2
        baseline = (middle + 19) * SCALE
        draw.text((left, baseline), "by", DIM, by, anchor="ls")
        draw.text((left + by.getlength("by "), baseline), margin, GOLD, number, anchor="ls")

    plain, bold = _font("Barlow-Regular", 29), _font("Barlow-Bold", 29)
    line = (height - FOOTER / 2 + 10) * SCALE
    draw.text((70 * SCALE, line), "Predicted winners in bold", DIM, plain, anchor="ls")
    right = (WIDTH - 70) * SCALE
    for text, colour, font in (
        ("  ·  mrda.github.io/awful", DIM, plain),
        ("Awful", CREAM, bold),
        ("Brought to you by ", DIM, plain),
    ):  # right to left
        draw.text((right, line), text, colour, font, anchor="rs")
        right -= font.getlength(text)

    finished = image.resize((WIDTH, height), Image.Resampling.LANCZOS)
    out = BytesIO()
    finished.save(out, "PNG", optimize=True)
    return out.getvalue(), WIDTH, height


def _background(width: int, height: int) -> Image.Image:
    """A fade from the top to two-thirds of the way down."""
    column = Image.new("RGB", (1, height))
    for y in range(height):
        share = min(1.0, y / (height * 0.66))
        column.putpixel(
            (0, y), tuple(round(a + (b - a) * share) for a, b in zip(TOP, BOTTOM, strict=True))
        )
    return column.resize((width, height))


def _team(
    image: Image.Image,
    draw: ImageDraw.ImageDraw,
    team: TeamInfo,
    middle: float,
    *,
    is_home: bool,
    wins: bool,
) -> None:
    """A team's badge and name: the home team on the left, the away team on the right."""
    badge = _badge(team, BADGE * SCALE)
    if not wins:
        badge.putalpha(badge.getchannel("A").point(lambda a: int(a * LOSER_BADGE)))
    x = SIDE + 25 if is_home else WIDTH - SIDE - 25 - BADGE
    image.paste(badge, (int(x * SCALE), int((middle - BADGE / 2) * SCALE)), badge)
    x = SIDE + NAME_X if is_home else WIDTH - SIDE - NAME_X
    font = _font("Barlow-Bold" if wins else "Barlow-Regular", 38)
    draw.text(
        (x * SCALE, (middle + 13) * SCALE),
        display_name(team.name),
        WHITE if wins else DIM,
        font,
        anchor="ls" if is_home else "rs",
    )


def _badge(team: TeamInfo, size: int) -> Image.Image:
    """The club's colours as a striped circle, like the web page's badges (R32)."""
    stripes = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(stripes)
    clubs = colours(team.name)
    for i, colour in enumerate(clubs):
        draw.rectangle((i * size / len(clubs), 0, (i + 1) * size / len(clubs), size), fill=colour)
    draw.ellipse((0, 0, size - 1, size - 1), outline="#7d8782", width=2 * SCALE)
    mask = Image.new("L", (size, size))
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    stripes.putalpha(mask)
    return stripes


def _ball(size: int) -> Image.Image:
    """awful's footy. Pillow can't read SVG, so football.png is a render of
    web/static/favicon.svg: make it again if that changes."""
    with Image.open(_FOOTBALL) as ball:
        return ball.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
