# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Command-line interface for awful."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from typer.core import TyperCommand

from awful import __version__, db
from awful.config import default_db_path
from awful.engines import load_engines, predict_games
from awful.render import round_view
from awful.rounds import Round, get_round, round_to_show, season_year
from awful.squiggle import SquiggleClient, Team
from awful.sync import SyncResult, needs_sync, sync

app = typer.Typer(
    name="awful",
    help="Predict Australian Football League (AFL) game results.",
    no_args_is_help=False,
    add_completion=False,
    rich_markup_mode="rich",
)
console = Console()
err_console = Console(stderr=True)


@dataclass
class State:
    db_path: Path


def _client() -> SquiggleClient:
    return SquiggleClient()


def _not_yet(feature: str) -> None:
    console.print(f"[bold]{feature}[/bold] [dim]— coming soon.[/dim]")


def _format_time(when: datetime) -> str:
    local = when.astimezone()
    return local.strftime("%-d %b %Y, %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def _format_years(years: list[int]) -> str:
    """Compact season list: 2017–2027, or 2025, 2027 when not contiguous."""
    years = sorted(years)
    if len(years) > 2 and years == list(range(years[0], years[-1] + 1)):
        return f"{years[0]}–{years[-1]}"
    return ", ".join(str(y) for y in years)


def _run_sync(conn: sqlite3.Connection) -> SyncResult:
    first_load = db.is_empty(conn)
    verb = "Downloading" if first_load else "Checking for"
    with console.status(f"{verb} AFL data…") as status:

        def on_season(year: int) -> None:
            status.update(f"{verb} AFL data · {year} season")

        with _client() as client:
            return sync(conn, client, on_season=on_season)


def _report_offline(conn: sqlite3.Connection, result: SyncResult) -> None:
    """Explain a failed sync; exit if there's nothing local to fall back on (SPEC R11)."""
    if db.is_empty(conn):
        err_console.print("[bold red]✗[/] Couldn't download AFL data.")
        err_console.print(f"[dim]  {result.error}[/dim]")
        err_console.print("[dim]  Check your connection, then run [bold]awful update[/bold].[/dim]")
        raise typer.Exit(1)
    last = db.last_sync(conn)
    since = f"last updated {_format_time(last)}" if last else "may be incomplete"
    err_console.print(f"[yellow]⚠[/] Stale data — couldn't reach Squiggle; {since}.")


@contextmanager
def _open(ctx: typer.Context) -> Iterator[sqlite3.Connection]:
    state: State = ctx.obj
    with closing(db.connect(state.db_path)) as conn:
        yield conn


def _teams(conn: sqlite3.Connection) -> dict[int, Team]:
    return {t.id: t for t in db.teams(conn)}


def _show_round(conn: sqlite3.Connection, rnd: Round) -> None:
    engines = load_engines(conn)
    predictions = predict_games(engines, rnd.games)
    names = [e.name for e in engines]
    console.print(round_view(rnd, _teams(conn), console, predictions, names))


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"awful {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    db_path: Annotated[
        Path | None,
        typer.Option(
            "--db",
            help="Database file to use.",
            show_default=f"{default_db_path()}".replace(str(Path.home()), "~"),
            dir_okay=False,
        ),
    ] = None,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            help="Show the version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Show the current round and each engine's predictions."""
    ctx.obj = State(db_path=db_path or default_db_path())
    if ctx.invoked_subcommand is None:
        with _open(ctx) as conn:
            if needs_sync(conn):
                result = _run_sync(conn)
                if not result.ok:
                    _report_offline(conn, result)
            rnd = round_to_show(conn)
            if rnd is None:
                _not_yet("Engine results")  # R5 fallback; filled in by milestone 7
                return
            _show_round(conn, rnd)


@app.command()
def update(ctx: typer.Context) -> None:
    """Fetch new fixture and results data."""
    with _open(ctx) as conn:
        result = _run_sync(conn)
        if not result.ok:
            _report_offline(conn, result)
            raise typer.Exit(1)
    if result.years_fetched:
        seasons = _format_years(result.years_fetched)
        console.print(f"[green]✓[/] Up to date · {seasons} · {result.games_stored:,} games")
    else:
        console.print("[green]✓[/] Up to date")


class _RoundCommand(TyperCommand):
    """Show the usage as `[YEAR] ROUND` rather than typer's default rendering."""

    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:
        return ["[YEAR] ROUND"]


@app.command("round", cls=_RoundCommand)
def round_(
    ctx: typer.Context,
    first: Annotated[int, typer.Argument(metavar="YEAR", show_default=False, min=0)],
    second: Annotated[
        int | None, typer.Argument(metavar="ROUND", show_default=False, min=0)
    ] = None,
) -> None:
    """Show a round and its predictions.

    [bold]awful round 6[/] shows round 6 of the current season;
    [bold]awful round 2021 6[/] shows round 6 of 2021. Round 0 is the Opening Round.
    """
    with _open(ctx) as conn:
        if second is not None:
            year, number = first, second
        else:
            number = first
            showing = round_to_show(conn)
            year = showing.year if showing else season_year()
        rnd = get_round(conn, year, number)
        if rnd is None:
            _report_missing_round(conn, year, number)
        _show_round(conn, rnd)


def _report_missing_round(conn: sqlite3.Connection, year: int, number: int) -> None:
    years = db.stored_years(conn)
    err_console.print(f"[bold red]✗[/] No {year} round {number} in the local data.")
    if years and year not in years:
        err_console.print(
            f"[dim]  awful keeps the last 10 completed seasons; "
            f"stored: {_format_years(years)}.[/dim]"
        )
    raise typer.Exit(1)


@app.command()
def engines() -> None:
    """Show each prediction engine's historical results."""
    _not_yet("Engine results")
