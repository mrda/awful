# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""rich views for the terminal."""

from __future__ import annotations

from datetime import datetime

from rich.console import Console, Group, RenderableType
from rich.measure import Measurement
from rich.table import Table
from rich.text import Text

from awful.engines import Prediction, consensus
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


def _tip(
    game: Game, prediction: Prediction | None, teams: dict[int, Team], *, strong: bool = True
) -> Text:
    """A tip like "SYD by 12", marked right or wrong once the game is played.

    Consensus tips are `strong` (bold); individual engine tips are lighter.
    """
    if prediction is None:
        return Text("–", style="dim")
    team = teams.get(prediction.winner_id)
    tip = Text(team.abbrev if team else "?", style="bold" if strong else "")
    if prediction.margin is not None:
        tip.append(f" by {round(prediction.margin)}", style="" if strong else "dim")
    correct = prediction.is_correct(game)
    if correct is not None:
        tip.append(" ")
        tip.append(*(("✓", "green") if correct else ("✗", "red")))
    return tip


def _consensus(
    game: Game, tips: dict[str, Prediction], teams: dict[int, Team]
) -> tuple[Text, Text]:
    """The engines' consensus tip, and how many engines back it (blank for one engine)."""
    combined = consensus(game.hteam_id, tips) if game.hteam_id is not None else None
    if combined is None:
        return Text(), Text()
    support = f"{combined.backers}/{combined.engines}" if combined.engines > 1 else ""
    return _tip(game, combined, teams), Text(support, style="dim")


ENGINE_INDENT = "  "


def _round_table(
    rnd: Round,
    teams: dict[int, Team],
    predictions: dict[int, dict[str, Prediction]],
    engine_names: list[str],
    *,
    show_venue: bool,
    short: bool,
    show_result: bool,
) -> Table:
    show_result = show_result and any(g.is_complete for g in rnd.games)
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
    if engine_names:
        table.add_column("Consensus", no_wrap=True)
        table.add_column(justify="right", no_wrap=True)
    if show_venue:
        table.add_column(style="dim", no_wrap=True)

    def row(
        first: Text,
        *,
        tip: Text | None = None,
        support: Text | None = None,
        game: Game | None = None,
    ) -> None:
        cells: list[Text] = [first]
        if game is None:
            cells += [Text(), Text(), Text()]
        else:
            cells += [
                _team(game, game.hteam_id, teams, short),
                _score(game),
                _team(game, game.ateam_id, teams, short),
            ]
        if show_result:
            cells.append(_result(game, teams) if game else Text())
        if engine_names:
            cells += [tip or Text(), support or Text()]
        if show_venue:
            cells.append(Text(game.venue) if game else Text())
        table.add_row(*cells)

    day = None
    for game in rnd.games:
        tips = predictions.get(game.id, {})
        if _day(game) != day:
            if day is not None:
                table.add_row()
            day = _day(game)
            table.add_row(Text(day, style="bold"))
        elif tips and engine_names:
            table.add_row()  # breathing room between games with engine lines
        tip, support = _consensus(game, tips, teams)
        row(_time(game), game=game, tip=tip, support=support)
        for name in engine_names if tips else []:
            row(
                Text(ENGINE_INDENT + name, style="dim"),
                tip=Text(ENGINE_INDENT) + _tip(game, tips.get(name), teams, strong=False),
            )
    return table


def round_view(
    rnd: Round,
    teams: dict[int, Team],
    console: Console,
    predictions: dict[int, dict[str, Prediction]] | None = None,
    engine_names: list[str] | None = None,
) -> RenderableType:
    """A round's games with the engines' consensus tip, and each engine's tip beneath (R6).

    The layout degrades to fit the terminal: first the venue is dropped, then team names
    are abbreviated, then the result column goes (scores and ✓/✗ still show the outcome).
    """
    title = Text.assemble((f"{rnd.year} · {rnd.name}", "bold"))
    if rnd.off_season:
        title.append("  next season", style="dim italic")

    layouts = [
        {"show_venue": True, "short": False, "show_result": True},
        {"show_venue": False, "short": False, "show_result": True},
        {"show_venue": False, "short": True, "show_result": True},
        {"show_venue": False, "short": True, "show_result": False},
    ]
    unbounded = console.options.update_width(10_000)
    for layout in layouts:
        table = _round_table(rnd, teams, predictions or {}, engine_names or [], **layout)
        if Measurement.get(console, unbounded, table).maximum <= console.width:
            break
    return Group(title, Text(), table)
