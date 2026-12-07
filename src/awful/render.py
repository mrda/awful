"""rich views for the terminal."""

from __future__ import annotations

from rich import box
from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from awful.rounds import Round
from awful.squiggle import Game

# Shorter display names where the official one is unwieldy in a table.
DISPLAY_NAMES = {"Greater Western Sydney": "GWS Giants"}


def display_name(name: str) -> str:
    return DISPLAY_NAMES.get(name, name)


def _when(game: Game) -> Text:
    local = game.start.astimezone()
    day = local.strftime("%a %-d %b")
    time = local.strftime("%-I:%M%p").lower()
    return Text.assemble((day, "bold"), " ", (time, "dim"))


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

    table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, header_style="dim")
    show_venue = width >= NARROW_WIDTH
    table.add_column("When", no_wrap=True, min_width=16)
    table.add_column("Home", justify="right", no_wrap=True)
    table.add_column("", justify="center", no_wrap=True, min_width=7)
    table.add_column("Away", no_wrap=True)
    if show_venue:
        table.add_column("Venue", style="dim", no_wrap=True, overflow="ellipsis")
    for game in rnd.games:
        cells = [
            _when(game),
            _team(game, game.hteam_id, names),
            _score(game),
            _team(game, game.ateam_id, names),
        ]
        table.add_row(*cells, game.venue) if show_venue else table.add_row(*cells)
    return Group(title, Text(), table)
