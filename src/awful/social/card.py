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
from awful.social import SITE_LABEL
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
MARGIN = 104  # a marked card's right margin, where the ticks and crosses go
TITLE_WIDTH = 860  # the most a title can take before it meets the footy

TOP, BOTTOM = (28, 58, 42), (12, 18, 16)  # the background fades from one to the other
PANEL, PANEL_EDGE = (255, 255, 255, 14), (255, 255, 255, 24)
GRASS_DARK, GRASS_LIGHT = "#3f8f5a", "#6bb384"
WHITE, CREAM, GOLD, DIM = "#ffffff", "#f4f1ea", "#f3b52a", "#a9b3ad"
GREEN_PEN, RED_PEN = "#6fe39b", "#ff6b5e"
LOSER_BADGE = 0.55  # how solid the losing team's badge is

_FONTS = Path(__file__).parent / "fonts"
_FOOTBALL = Path(__file__).parent / "football.png"


@cache
def _font(name: str, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(_FONTS / f"{name}.ttf"), size * SCALE)


def draw_card(
    title: str, games: list[TippedGame], *, marked: bool = False
) -> tuple[bytes, int, int]:
    """The card as a PNG, with its width and height. `title` is e.g. "Round 1, 2027".

    A `marked` card is gone over by hand like homework: a tick, cross or "draw" in the
    margin for each game, the tipped margin crossed out, the real one beside it, and a score
    at the top.
    """
    height = HEADER + len(games) * (ROW + GAP) - GAP + FOOTER
    image = _background(WIDTH * SCALE, height * SCALE)
    draw = ImageDraw.Draw(image, "RGBA")

    def at(*points: float) -> tuple[float, ...]:
        return tuple(p * SCALE for p in points)

    for i in range(WIDTH // 60):
        colour = GRASS_LIGHT if i % 2 else GRASS_DARK
        draw.rectangle(at(i * 60, 0, (i + 1) * 60, GRASS), fill=colour)

    heading = _font("BarlowCondensed-Bold", 92)
    name = "Footy Tip Results" if marked else "Footy Tip Predictions"
    draw.text((70 * SCALE, 142 * SCALE), name, CREAM, heading, anchor="ls")
    fitted = heading
    if (length := heading.getlength(title)) > TITLE_WIDTH * SCALE:
        fitted = _font("BarlowCondensed-Bold", int(92 * TITLE_WIDTH * SCALE / length))
    draw.text((70 * SCALE, 228 * SCALE), title, GOLD, fitted, anchor="ls")
    ball = _ball(150 * SCALE)
    image.paste(ball, (int((WIDTH - 220) * SCALE), 86 * SCALE), ball)

    if marked:
        _grade(draw, sum(g.outcome.correct for g in games if g.outcome), len(games))
    edge = WIDTH - SIDE - (MARGIN if marked else 0)  # the panels' right side
    for i, game in enumerate(games):
        top = HEADER + i * (ROW + GAP)
        middle = top + ROW / 2
        draw.rounded_rectangle(
            at(SIDE, top, edge, top + ROW),
            radius=22 * SCALE,
            fill=PANEL,
            outline=PANEL_EDGE,
            width=SCALE,
        )
        for team, is_home in ((game.home, True), (game.away, False)):
            _team(
                image,
                draw,
                team,
                middle,
                edge=edge,
                size=34 if marked else 38,  # the corrections need the room
                is_home=is_home,
                wins=team == game.winner,
            )
        if marked:
            _mark(draw, game, i, middle, edge)
            continue
        by, number = _font("BarlowCondensed-Bold", 28), _font("BarlowCondensed-Bold", 54)
        margin = str(game.margin)
        left = WIDTH * SCALE / 2 - (by.getlength("by ") + number.getlength(margin)) / 2
        baseline = (middle + 19) * SCALE
        draw.text((left, baseline), "by", DIM, by, anchor="ls")
        draw.text((left + by.getlength("by "), baseline), margin, GOLD, number, anchor="ls")

    plain, bold = _font("Barlow-Regular", 29), _font("Barlow-Bold", 29)
    line = (height - FOOTER / 2 + 10) * SCALE
    note = "awful's tips in bold" if marked else "Predicted winners in bold"
    draw.text((70 * SCALE, line), note, DIM, plain, anchor="ls")
    right = (WIDTH - 70) * SCALE
    for text, colour, font in (
        (f"  ·  {SITE_LABEL}", DIM, plain),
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


# --- marking ---------------------------------------------------------------------------


def _pen(
    draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], colour: str, width: float
) -> None:
    """A smooth pen stroke through `points`, with rounded ends."""
    ends = [points[0], *points, points[-1]]
    r = width * SCALE / 2
    for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:], strict=False):  # Catmull-Rom
        for step in range(41):
            t = step / 40
            x, y = (
                SCALE
                * 0.5
                * (
                    2 * b[k]
                    + (c[k] - a[k]) * t
                    + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t**2
                    + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t**3
                )
                for k in (0, 1)
            )
            draw.ellipse((x - r, y - r, x + r, y + r), fill=colour)


def _grade(draw: ImageDraw.ImageDraw, right: int, total: int) -> None:
    """The round's score, circled by hand beside the heading."""
    x, y = 800, 108
    draw.text(
        (x * SCALE, y * SCALE), f"{right}/{total}", RED_PEN, _font("Caveat-Bold", 84), anchor="mm"
    )
    loop = [(52, -46), (-10, -56), (-76, -30), (-86, 14), (-40, 50), (34, 52), (86, 22), (78, -26)]
    loop += [(30, -54), (-22, -50)]  # overlapping where it started
    _pen(draw, [(x + dx, y + dy) for dx, dy in loop], RED_PEN, 5)


def _mark(
    draw: ImageDraw.ImageDraw, game: TippedGame, row: int, middle: float, edge: float
) -> None:
    """One game, marked: its tipped margin crossed out with the real one beside it, and a
    tick, cross or "draw" in the margin."""
    assert game.outcome is not None
    colour = GREEN_PEN if game.outcome.correct else RED_PEN
    wobble = (-1, 1.5, 0, 2, -2, 1, -0.5, 2.5, -1.5)[row % 9]  # so no two rows look stamped

    by, number, hand = (
        _font("BarlowCondensed-Bold", 26),
        _font("BarlowCondensed-Bold", 46),
        _font("Caveat-Bold", 58),
    )
    margin, written = str(game.margin), game.correction
    if len(written) > 3:
        hand = _font("Caveat-Bold", 50)  # "GEE 20" between two long names
    lead, printed = by.getlength("by ") / SCALE + 5, number.getlength(margin) / SCALE
    left = (SIDE + edge) / 2 - (lead + printed + 14 + hand.getlength(written) / SCALE) / 2
    baseline = middle + 16
    draw.text((left * SCALE, baseline * SCALE), "by", DIM, by, anchor="ls")
    x = left + lead
    ink = GOLD if game.spot_on else CREAM
    draw.text((x * SCALE, baseline * SCALE), margin, ink, number, anchor="ls")
    if not game.spot_on:
        across = [
            (x - 7, middle + 7 + wobble),
            (x + printed / 2, middle - 1),
            (x + printed + 7, middle - 9),
        ]
        _pen(draw, across, colour, 4)
    draw.text(
        ((x + printed + 14) * SCALE, (baseline + 2 + wobble) * SCALE),
        written,
        colour,
        hand,
        anchor="ls",
    )

    x, y = edge + MARGIN / 2 + 8 + wobble, middle + wobble
    if game.outcome.winner is None:  # counts as right, so it's in green
        draw.text((x * SCALE, y * SCALE), "draw", colour, _font("Caveat-Bold", 56), anchor="mm")
    elif game.outcome.correct:
        _pen(
            draw, [(x - 30, y + 2), (x - 12, y + 26), (x + 8, y - 10), (x + 38, y - 42)], colour, 8
        )
    else:
        _pen(draw, [(x - 26, y - 28), (x + 2, y + 1), (x + 28, y + 27)], colour, 8)
        _pen(draw, [(x + 27, y - 31), (x - 3, y + 2), (x - 28, y + 30)], colour, 8)


def _team(
    image: Image.Image,
    draw: ImageDraw.ImageDraw,
    team: TeamInfo,
    middle: float,
    *,
    edge: float,
    size: int,
    is_home: bool,
    wins: bool,
) -> None:
    """A team's badge and name: the home team on the left, the away team on the right."""
    badge = _badge(team, BADGE * SCALE)
    if not wins:
        badge.putalpha(badge.getchannel("A").point(lambda a: int(a * LOSER_BADGE)))
    x = SIDE + 25 if is_home else edge - 25 - BADGE
    image.paste(badge, (int(x * SCALE), int((middle - BADGE / 2) * SCALE)), badge)
    x = SIDE + NAME_X if is_home else edge - NAME_X
    font = _font("Barlow-Bold" if wins else "Barlow-Regular", size)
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
