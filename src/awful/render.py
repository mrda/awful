# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""rich views for the terminal."""

from __future__ import annotations

from datetime import datetime

from rich.console import Console, Group, RenderableType
from rich.measure import Measurement
from rich.table import Table
from rich.text import Text

from awful.engines import Prediction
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


def _tip(game: Game, prediction: Prediction | None, teams: dict[int, Team]) -> Text:
    """An engine's tip, marked right or wrong once the game is played."""
    if prediction is None:
        return Text("–", style="dim")
    team = teams.get(prediction.winner_id)
    abbrev = team.abbrev if team else "?"
    tip = Text(abbrev, style="bold")
    if prediction.margin is not None:
        tip.append(f" by {round(prediction.margin)}")
    correct = prediction.is_correct(game)
    if correct is not None:
        tip.append(" ")
        tip.append(*(("✓", "green") if correct else ("✗", "red")))
    return tip


def _round_table(
    rnd: Round,
    teams: dict[int, Team],
    predictions: dict[int, dict[str, Prediction]],
    engine_names: list[str],
    *,
    show_venue: bool,
    short: bool,
) -> Table:
    show_result = any(g.is_complete for g in rnd.games)
    table = Table(
        box=None,
        show_header=bool(engine_names),
        header_style="dim",
        pad_edge=False,
        padding=(0, 1),
    )
    table.add_column(no_wrap=True, min_width=11)
    table.add_column(justify="right", no_wrap=True)
    table.add_column(justify="center", no_wrap=True, min_width=7)
    table.add_column(no_wrap=True)
    if show_result:
        table.add_column(no_wrap=True, min_width=9)
    for name in engine_names:
        table.add_column(name, no_wrap=True, min_width=5)
    if show_venue:
        table.add_column(style="dim", no_wrap=True)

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
        tips = predictions.get(game.id, {})
        cells.extend(_tip(game, tips.get(name), teams) for name in engine_names)
        if show_venue:
            cells.append(Text(game.venue))
        table.add_row(*cells)
    return table


def round_view(
    rnd: Round,
    teams: dict[int, Team],
    console: Console,
    predictions: dict[int, dict[str, Prediction]] | None = None,
    engine_names: list[str] | None = None,
) -> RenderableType:
    """A round's games, with each engine's tip in a column headed by its name (R6, R17).

    The layout degrades to fit the terminal: first the venue is dropped, then team names
    are abbreviated, so scores, results and tips are never truncated.
    """
    title = Text.assemble((f"{rnd.year} · {rnd.name}", "bold"))
    if rnd.off_season:
        title.append("  next season", style="dim italic")

    layouts = [
        {"show_venue": True, "short": False},
        {"show_venue": False, "short": False},
        {"show_venue": False, "short": True},
    ]
    unbounded = console.options.update_width(10_000)
    for layout in layouts:
        table = _round_table(rnd, teams, predictions or {}, engine_names or [], **layout)
        if Measurement.get(console, unbounded, table).maximum <= console.width:
            break
    return Group(title, Text(), table)
