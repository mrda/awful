# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""rich views for the terminal."""

from __future__ import annotations

from datetime import datetime

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from awful.rounds import Round
from awful.squiggle import Game, Team
from awful.venues import zone

# Shorter display names where the official one is unwieldy in a table.
DISPLAY_NAMES = {"Greater Western Sydney": "GWS Giants"}


def display_name(name: str) -> str:
    return DISPLAY_NAMES.get(name, name)


def _local(game: Game) -> datetime:
    return game.start.astimezone(zone(game.venue))


def _day(game: Game) -> str:
    return _local(game).strftime("%a %-d %b")


def _time(game: Game) -> Text:
    """Start time in the ground's local time, e.g. "7:30pm AEDT" or "2pm AEST"."""
    local = _local(game)
    time = local.strftime("%-I:%M%p" if local.minute else "%-I%p").lower()
    return Text.assemble(time, " ", (local.tzname() or "", "dim"))


def _team(game: Game, team_id: int | None, teams: dict[int, Team], short: bool) -> Text:
    team = teams.get(team_id) if team_id is not None else None
    if team is None:
        name = "TBC"
    else:
        name = team.abbrev if short else display_name(team.name)
    if game.is_complete and not game.is_draw:
        return Text(name, style="bold" if game.winner_id == team_id else "dim")
    return Text(name)


def _score(game: Game) -> Text:
    if not game.is_complete:
        return Text("v", style="dim")
    return Text(f"{game.hscore}–{game.ascore}", style="bold")


def _result(game: Game, teams: dict[int, Team]) -> Text:
    """e.g. "SYD by 63" or "Draw"; blank until the game is complete."""
    if not game.is_complete:
        return Text()
    if game.is_draw:
        return Text("Draw", style="italic")
    winner = teams.get(game.winner_id)
    abbrev = winner.abbrev if winner else "?"
    return Text.assemble((abbrev, "bold"), f" by {abs(game.hscore - game.ascore)}")


# Below NARROW_WIDTH the venue column is dropped; below COMPACT_WIDTH (when results are
# shown) teams are abbreviated so nothing is truncated.
NARROW_WIDTH = 86
COMPACT_WIDTH = 72


def round_view(rnd: Round, teams: dict[int, Team], width: int = 80) -> RenderableType:
    title = Text.assemble((f"{rnd.year} · {rnd.name}", "bold"))
    if rnd.off_season:
        title.append("  next season", style="dim italic")

    show_result = any(g.is_complete for g in rnd.games)
    show_venue = width >= (NARROW_WIDTH if show_result else NARROW_WIDTH - 10)
    short = show_result and width < COMPACT_WIDTH

    table = Table(box=None, show_header=False, pad_edge=False, padding=(0, 1))
    table.add_column(no_wrap=True, min_width=11)
    table.add_column(justify="right", no_wrap=True)
    table.add_column(justify="center", no_wrap=True, min_width=7)
    table.add_column(no_wrap=True)
    if show_result:
        table.add_column(no_wrap=True, min_width=9)
    if show_venue:
        table.add_column(style="dim", no_wrap=True, overflow="ellipsis")

    day = None
    for game in rnd.games:
        if _day(game) != day:
            if day is not None:
                table.add_row()
            day = _day(game)
            table.add_row(Text(day, style="bold"))
        cells = [
            _time(game),
            _team(game, game.hteam_id, teams, short),
            _score(game),
            _team(game, game.ateam_id, teams, short),
        ]
        if show_result:
            cells.append(_result(game, teams))
        if show_venue:
            cells.append(Text(game.venue))
        table.add_row(*cells)
    return Group(title, Text(), table)
