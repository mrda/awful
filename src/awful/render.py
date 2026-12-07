"""rich views for the terminal."""

from __future__ import annotations

from datetime import datetime

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from awful.rounds import Round
from awful.squiggle import Game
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


def _team(game: Game, team_id: int | None, names: dict[int, str]) -> Text:
    name = display_name(names.get(team_id, "TBC")) if team_id is not None else "TBC"
    if game.is_complete and not game.is_draw:
        return Text(name, style="bold" if game.winner_id == team_id else "dim")
    return Text(name)


def _score(game: Game) -> Text:
    if not game.is_complete:
        return Text("v", style="dim")
    return Text(f"{game.hscore}–{game.ascore}", style="bold")


# Below this terminal width the venue column is dropped so scores and teams stay intact.
NARROW_WIDTH = 76


def round_view(rnd: Round, names: dict[int, str], width: int = 80) -> RenderableType:
    title = Text.assemble((f"{rnd.year} · {rnd.name}", "bold"))
    if rnd.off_season:
        title.append("  next season", style="dim italic")

    table = Table(box=None, show_header=False, pad_edge=False, padding=(0, 1))
    show_venue = width >= NARROW_WIDTH
    table.add_column(no_wrap=True, min_width=11)
    table.add_column(justify="right", no_wrap=True)
    table.add_column(justify="center", no_wrap=True, min_width=7)
    table.add_column(no_wrap=True)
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
            _team(game, game.hteam_id, names),
            _score(game),
            _team(game, game.ateam_id, names),
        ]
        table.add_row(*cells, game.venue) if show_venue else table.add_row(*cells)
    return Group(title, Text(), table)
