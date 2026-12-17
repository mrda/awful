# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Command-line interface for awful."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from typer.core import TyperCommand, TyperGroup

from awful import __version__, db
from awful.config import default_db_path
from awful.engines import (
    CONSENSUS_EXPLANATION,
    change_weights,
    consensus_weights,
    engine_classes,
    find_engine,
    load_engines,
    predict_games,
    round_start,
)
from awful.evaluation import evaluate
from awful.ladder import ladder
from awful.render import (
    consensus_view,
    engines_view,
    explain_view,
    grounds_view,
    percent,
    retune_view,
    round_view,
    table_view,
)
from awful.roundinfo import after_label, games_still_to_play
from awful.rounds import Round, get_round, round_to_show, season_year
from awful.sources import DataSource, SourceError
from awful.squiggle import SquiggleClient, Team
from awful.sync import SyncResult, needs_sync, sync


class _CleanHelp:
    """Hide typer's "<bool>" type label on the built-in --help option."""

    def get_help_option(self, ctx: typer.Context):  # type: ignore[no-untyped-def]
        option = super().get_help_option(ctx)  # type: ignore[misc]
        if option is not None:
            option.metavar = ""
        return option


class _Command(_CleanHelp, TyperCommand):
    pass


class _Group(_CleanHelp, TyperGroup):
    pass


app = typer.Typer(
    cls=_Group,
    name="awful",
    help="Predict Australian Football League (AFL) game results.",
    no_args_is_help=False,
    add_completion=False,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
)
console = Console(highlight=False)
err_console = Console(stderr=True, highlight=False)


@dataclass
class State:
    db_path: Path
    source: str = "squiggle"


def _client(source: str = "squiggle") -> DataSource:
    """The data source to sync from (SPEC R43): Squiggle unless asked otherwise."""
    if source == "apisports":
        from awful.apisports import ApiSportsClient

        return ApiSportsClient()
    return SquiggleClient()


SOURCE_NAMES = {"squiggle": "Squiggle", "apisports": "API-Sports"}


class Source(StrEnum):
    squiggle = "squiggle"
    apisports = "apisports"


def _format_time(when: datetime) -> str:
    local = when.astimezone()
    return local.strftime("%-d %b %Y, %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def _format_years(years: list[int]) -> str:
    """Compact season list: 2017–2027, 2025, 2027, or 2016–2021, 2025–2027 (runs of
    three or more seasons become a range)."""
    runs: list[list[int]] = []
    for year in sorted(set(years)):
        if runs and year == runs[-1][-1] + 1:
            runs[-1].append(year)
        else:
            runs.append([year])
    parts = []
    for run in runs:
        parts += [f"{run[0]}–{run[-1]}"] if len(run) > 2 else [str(y) for y in run]
    return ", ".join(parts)


def _run_sync(conn: sqlite3.Connection, source: str = "squiggle") -> SyncResult:
    first_load = db.is_empty(conn)
    verb = "Downloading" if first_load else "Checking for"
    with console.status(f"{verb} AFL data…") as status:

        def on_season(year: int) -> None:
            status.update(f"{verb} AFL data · {year} season")

        try:
            client = _client(source)
        except SourceError as exc:  # e.g. API-Sports without a key
            return SyncResult(error=str(exc))
        with client:
            result = sync(conn, client, on_season=on_season)
    _report_unavailable(source, result)
    return result


def _report_unavailable(source: str, result: SyncResult) -> None:
    """Note seasons the source couldn't provide (e.g. not on the account's plan)."""
    if not result.unavailable:
        return
    years = _format_years(list(result.unavailable))
    plural = "s" if len(result.unavailable) > 1 else ""
    err_console.print(
        f"[yellow]⚠[/] {SOURCE_NAMES.get(source, source)} couldn't provide the {years} "
        f"season{plural}, so {'they weren' if plural else 'it wasn'}'t updated."
    )
    err_console.print(f"[dim]  {next(iter(result.unavailable.values()))}[/dim]")


def _report_offline(conn: sqlite3.Connection, result: SyncResult, source: str = "squiggle") -> None:
    """Explain a failed sync; exit if there's nothing local to fall back on (SPEC R11)."""
    if db.is_empty(conn):
        err_console.print("[bold red]✗[/] Couldn't download AFL data.")
        err_console.print(f"[dim]  {result.error}[/dim]")
        err_console.print("[dim]  Check your connection, then run [bold]awful update[/bold].[/dim]")
        raise typer.Exit(1)
    last = db.last_sync(conn)
    since = f"last updated {_format_time(last)}" if last else "may be incomplete"
    name = SOURCE_NAMES.get(source, source)
    err_console.print(f"[yellow]⚠[/] Stale data — couldn't reach {name}; {since}.")
    err_console.print(f"[dim]  {result.error}[/dim]")


@contextmanager
def _open(ctx: typer.Context) -> Iterator[sqlite3.Connection]:
    state: State = ctx.obj
    try:
        conn = db.connect(state.db_path)
    except (OSError, sqlite3.Error) as exc:
        err_console.print(
            f"[bold red]✗[/] Couldn't open the database at {_home_relative(state.db_path)}."
        )
        err_console.print(f"[dim]  {_reason(exc)}[/dim]")
        err_console.print("[dim]  Choose another file with [bold]--db FILE[/bold].[/dim]")
        raise typer.Exit(1) from None
    with closing(conn):
        yield conn


def _reason(exc: Exception) -> str:
    """A short, human description of why opening the database failed."""
    text = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def _teams(conn: sqlite3.Connection) -> dict[int, Team]:
    return {t.id: t for t in db.teams(conn)}


def _show_round(conn: sqlite3.Connection, rnd: Round) -> None:
    engines = load_engines(conn)
    predictions = predict_games(engines, rnd.games)
    names = [e.name for e in engines]
    weights = consensus_weights(conn, at=round_start(rnd.games))
    console.print(round_view(rnd, _teams(conn), console, predictions, names, weights))


def _home_relative(path: Path) -> str:
    return str(path).replace(str(Path.home()), "~", 1)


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
            help=f"Database file to use (default: {_home_relative(default_db_path())}).",
            show_default=False,
            dir_okay=False,
            metavar="FILE",
        ),
    ] = None,
    source: Annotated[
        Source,
        typer.Option(
            "--source",
            help="Where to download AFL data from: squiggle (the default), or apisports "
            "(needs APISPORTS_KEY set to your API-Sports key).",
            case_sensitive=False,
            show_default=False,
            metavar="SOURCE",
        ),
    ] = Source.squiggle,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-v",
            help="Show the version and exit.",
            callback=_version_callback,
            is_eager=True,
            metavar="",
        ),
    ] = False,
) -> None:
    """Show the current round and each engine's predictions."""
    ctx.obj = State(db_path=db_path or default_db_path(), source=source.value)
    if ctx.invoked_subcommand is None:
        with _open(ctx) as conn:
            if needs_sync(conn):
                result = _run_sync(conn, ctx.obj.source)
                if not result.ok:
                    _report_offline(conn, result, ctx.obj.source)
            rnd = round_to_show(conn)
            if rnd is None:  # off-season with no fixture yet: show engine history (R5)
                _show_engines(conn)
                return
            _show_round(conn, rnd)


@app.command(cls=_Command)
def update(ctx: typer.Context) -> None:
    """Fetch new fixture and results data."""
    with _open(ctx) as conn:
        result = _run_sync(conn, ctx.obj.source)
        if not result.ok:
            _report_offline(conn, result, ctx.obj.source)
            raise typer.Exit(1)
    if result.years_fetched:
        seasons = _format_years(result.years_fetched)
        console.print(f"[green]✓[/] Up to date · {seasons} · {result.games_stored:,} games")
    else:
        console.print("[green]✓[/] Up to date")


class _RoundCommand(_Command):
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


class _LadderCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:
        return ["[YEAR [ROUND]]"]


@app.command("ladder", cls=_LadderCommand)
def ladder_command(
    ctx: typer.Context,
    year: Annotated[int | None, typer.Argument(metavar="YEAR", show_default=False, min=0)] = None,
    number: Annotated[
        int | None, typer.Argument(metavar="ROUND", show_default=False, min=0)
    ] = None,
) -> None:
    """Show the premiership ladder for a season.

    [bold]awful ladder[/] shows this year's ladder; [bold]awful ladder 2021[/] shows the ladder
    at the end of the 2021 home-and-away season; [bold]awful ladder 2021 6[/] shows it
    after round 6.
    """
    if year is None:
        year = season_year()
    with _open(ctx) as conn:
        if number is not None:
            rnd = get_round(conn, year, number)
            if rnd is None:
                _report_missing_round(conn, year, number)
            label = after_label(rnd.name) + games_still_to_play(rnd.games)
        else:
            games = [g for g in db.season_games(conn, year) if not g.is_final]
            if not games:
                _report_missing_season(conn, year)
            played = [g for g in games if g.is_complete]
            if not played and db.season_games(conn, year - 1):
                # Nothing played yet: the previous season's final table stands (SPEC R25).
                label = f"final · {year} season yet to start"
                year -= 1
            elif not played:
                label = "before the season"
            elif len(played) == len(games):
                label = "final"
            else:
                latest = max(played, key=lambda g: (g.round, g.start))
                label = after_label(latest.roundname) + games_still_to_play(games)
        entries = ladder(conn, year, number)
        console.print(table_view(year, label, entries, _teams(conn), console))


def _report_missing_season(conn: sqlite3.Connection, year: int) -> None:
    years = db.stored_years(conn)
    err_console.print(f"[bold red]✗[/] No {year} season in the local data.")
    if years:
        err_console.print(
            f"[dim]  awful keeps the last 10 completed seasons; "
            f"stored: {_format_years(years)}.[/dim]"
        )
    raise typer.Exit(1)


def _show_engines(conn: sqlite3.Connection) -> None:
    with console.status("Scoring engines…") as status:
        result = evaluate(
            conn,
            on_season=lambda y: status.update(f"Scoring engines · {y}"),
            walk_forward=True,
            on_step=lambda text: status.update(f"{text}…"),
        )
    console.print(engines_view(result, consensus_weights(conn), console))


engines_app = typer.Typer(
    cls=_Group,
    help="Show how each prediction engine would have tipped past seasons.",
    rich_markup_mode="rich",
)
app.add_typer(engines_app, name="engines")


@engines_app.callback(invoke_without_command=True)
def engines(ctx: typer.Context) -> None:
    """Show how each prediction engine would have tipped past seasons."""
    if ctx.invoked_subcommand is None:
        with _open(ctx) as conn:
            _show_engines(conn)


class _ExplainCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:
        return ["[ENGINE]"]


@engines_app.command("explain", cls=_ExplainCommand)
def engines_explain(
    ctx: typer.Context,
    name: Annotated[str | None, typer.Argument(metavar="ENGINE", show_default=False)] = None,
) -> None:
    """Explain in detail how each prediction engine works.

    [bold]awful engines explain[/] covers every engine and the consensus;
    [bold]awful engines explain Elo[/] covers just one (names aren't case-sensitive).
    """
    with _open(ctx) as conn:
        weights = consensus_weights(conn)
    classes = engine_classes()
    if name is not None:
        found = find_engine(name)
        if found is None:
            err_console.print(f"[bold red]✗[/] No engine called {name!r}.")
            err_console.print(
                "[dim]  Run [bold]awful engines explain[/bold] to see them all.[/dim]"
            )
            raise typer.Exit(1)
        classes = [found]
    explained = [(c.name, c.explanation) for c in classes]
    console.print(explain_view(explained, weights, CONSENSUS_EXPLANATION if name is None else None))


# --- consensus weights (SPEC R20) ---------------------------------------------

consensus_app = typer.Typer(
    cls=_Group,
    help="Show or change how much each engine counts towards the consensus.",
    rich_markup_mode="rich",
)
app.add_typer(consensus_app, name="consensus")


def _show_consensus(conn: sqlite3.Connection) -> None:
    custom = set(db.engine_weights(conn)) & {c.name for c in engine_classes()}
    descriptions = {c.name: c.description for c in engine_classes()}
    console.print(consensus_view(consensus_weights(conn), custom, descriptions))


@consensus_app.callback(invoke_without_command=True)
def consensus_show(ctx: typer.Context) -> None:
    """Show each engine's share of the consensus."""
    if ctx.invoked_subcommand is None:
        with _open(ctx) as conn:
            _show_consensus(conn)


def _parse_rating(text: str) -> tuple[str, float]:
    name, sep, value = text.rpartition("=")
    engine = find_engine(name.strip()) if sep else None
    if engine is None:
        known = ", ".join(f'"{c.name}"' for c in engine_classes())
        raise typer.BadParameter(f"{text!r} — expected ENGINE=PERCENT; engines: {known}")
    try:
        weight = float(value.strip().removesuffix("%"))
    except ValueError:
        raise typer.BadParameter(f"{text!r} — {value!r} isn't a number") from None
    if not 0 <= weight <= 100:
        raise typer.BadParameter(f"{text!r} — percentages must be between 0 and 100")
    return engine.name, weight


class _SetCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:
        return ["ENGINE=PERCENT..."]


def _rebalance(current: dict[str, float], updates: dict[str, float]) -> dict[str, float]:
    """Apply `updates`, scaling the engines not mentioned so the total is 100%.

    Unmentioned engines keep their proportions to each other (or share equally if they
    all have no weight). If every engine is mentioned, nothing is adjusted.
    """
    others = [name for name in current if name not in updates]
    remaining = 100 - sum(updates.values())
    if not others or remaining < 0:
        return current | updates
    base = sum(current[name] for name in others)
    scaled = {
        name: remaining * (current[name] / base if base else 1 / len(others)) for name in others
    }
    return current | updates | scaled


@consensus_app.command("set", cls=_SetCommand)
def consensus_set(
    ctx: typer.Context,
    ratings: Annotated[
        list[str],
        typer.Argument(
            metavar="ENGINE=PERCENT...",
            help='e.g. [bold]"Ladder=70" "Home Ground=30"[/]. Must total 100%.',
            show_default=False,
        ),
    ],
) -> None:
    """Change engines' shares of the consensus; the new shares are saved.

    Engines you don't mention are scaled to make the total 100%, e.g.
    [bold]awful consensus set Ladder=80[/] gives the other engines 20% between them.
    """
    updates = dict(_parse_rating(r) for r in ratings)
    with _open(ctx) as conn:
        current = consensus_weights(conn)
        weights = _rebalance(current, updates)
        total = sum(weights.values())
        if abs(total - 100) > 1e-6:
            err_console.print(
                f"[bold red]✗[/] Weights must total 100%, but these come to {total:g}%."
            )
            raise typer.Exit(1)
        change_weights(conn, weights)
        console.print("[green]✓[/] Consensus weights saved")
        adjusted = [n for n in weights if n not in updates and weights[n] != current[n]]
        if adjusted:
            names = ", ".join(f"{n} to {percent(weights[n])}" for n in adjusted)
            console.print(f"[dim]  Adjusted {names} so the total is 100%.[/dim]")
        console.print()
        _show_consensus(conn)


@consensus_app.command("reset", cls=_Command)
def consensus_reset(ctx: typer.Context) -> None:
    """Restore every engine's default share of the consensus."""
    with _open(ctx) as conn:
        change_weights(conn, None)
        console.print("[green]✓[/] Consensus weights reset to defaults")
        console.print()
        _show_consensus(conn)


@app.command(
    cls=_Command,
    help=(
        "Search for the consensus weights that tip the most games right.\n\n"
        "Tries many weightings of the engines over every stored season and keeps the one "
        "with the most correct tips (then the smaller margin error). It also checks the "
        "result on seasons it didn't tune on. Nothing is saved unless you add [bold]--apply[/]."
    ),
)
def retune(
    ctx: typer.Context,
    minimum: Annotated[
        int,
        typer.Option("--min", min=1, max=10, help="Smallest share (percent) any engine may have."),
    ] = 3,
    restarts: Annotated[
        int, typer.Option(min=0, help="Extra random starting points for the search.")
    ] = 20,
    seed: Annotated[int, typer.Option(help="Seeds the random starts, so runs repeat.")] = 0,
    apply: Annotated[
        bool,
        typer.Option(
            "--apply", metavar=" ", show_default=False, help="Save the best weights found."
        ),
    ] = False,
) -> None:
    """Search for the consensus weights that tip the most games right."""
    from awful import retune as tuning

    with _open(ctx) as conn:
        current = consensus_weights(conn)
        with console.status("Running the engines…") as status:
            cache = tuning.collect(
                conn, on_season=lambda year: status.update(f"Running the engines · {year}")
            )
            if not cache.games:
                err_console.print("[bold red]✗[/] No completed games to tune on yet.")
                err_console.print("[dim]  Run [bold]awful update[/bold] first.[/dim]")
                raise typer.Exit(1)
            outcome = tuning.retune(
                cache,
                current,
                floor=minimum,
                restarts=restarts,
                seed=seed,
                on_step=lambda text: status.update(f"{text}…"),
            )
        if apply:
            change_weights(conn, {n: float(w) for n, w in outcome.best.weights.items()})
        console.print(retune_view(outcome, saved=apply))
        if apply:
            console.print()
            _show_consensus(conn)


class _GroundsCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:
        return ["[TEAM]"]


def _find_team(teams: list[Team], text: str) -> Team | None:
    """A club by name, abbreviation or the start of its name, ignoring case."""
    wanted = text.strip().casefold()
    for team in teams:
        if wanted in (team.name.casefold(), team.abbrev.casefold()):
            return team
    matches = [t for t in teams if t.name.casefold().startswith(wanted)]
    return matches[0] if len(matches) == 1 else None


@app.command("grounds", cls=_GroundsCommand)
def grounds_command(
    ctx: typer.Context,
    team: Annotated[str | None, typer.Argument(metavar="TEAM", show_default=False)] = None,
) -> None:
    """Show what each club's home grounds are worth, as awful measures them now.

    Worked out from the stored results every time, so it follows the data.

    [bold]awful grounds geelong[/] shows one club: a name, its start or an abbreviation
    such as [bold]GEE[/].
    """
    from awful.grounds import GroundModel

    with _open(ctx) as conn:
        model = GroundModel(conn)
        fit = model.latest(datetime.now(UTC))
        clubs = [t for t in db.teams(conn) if fit.grounds(t.id)]
        if team is not None:
            found = _find_team(clubs, team)
            if found is None:
                err_console.print(f"[bold red]✗[/] No club called {team!r} has home grounds.")
                names = ", ".join(t.name for t in clubs)
                if names:
                    err_console.print(f"[dim]  Clubs: {names}.[/dim]")
                raise typer.Exit(1)
            clubs = [found]
        console.print(grounds_view(fit, {t.id: t for t in clubs}, console))


@app.command(cls=_Command)
def serve(
    ctx: typer.Context,
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.", min=1, max=65535)] = 8000,
    open_browser: Annotated[
        bool,
        typer.Option(
            "--open",
            metavar=" ",
            show_default=False,
            help="Open the page in your browser once it's running.",
        ),
    ] = False,
) -> None:
    """Serve the web front end on this machine (read-only; never downloads data)."""
    import socket

    import uvicorn

    from awful.web.app import create_app

    state: State = ctx.obj
    if not state.db_path.exists():
        err_console.print(f"[bold red]✗[/] No database at {_home_relative(state.db_path)}.")
        err_console.print("[dim]  Run [bold]awful update[/bold] (or ./setup.sh) first.[/dim]")
        raise typer.Exit(1)
    try:
        with socket.create_server((host, port)):
            pass
    except OSError:
        err_console.print(f"[bold red]✗[/] Couldn't listen on {host}:{port}.")
        err_console.print("[dim]  Something else may be using it. Try [bold]--port[/bold].[/dim]")
        raise typer.Exit(1) from None
    url_host = "127.0.0.1" if host in ("", "0.0.0.0", "::") else host
    console.print(f"[green]✓[/] awful is serving at [bold]http://{host}:{port}[/bold]")
    console.print("[dim]  Press Ctrl-C to stop.[/dim]")
    if open_browser:
        _open_when_ready(f"http://{url_host}:{port}", url_host, port)
    uvicorn.run(
        create_app(state.db_path), host=host, port=port, log_level="warning", access_log=False
    )


class _StaticCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:
        return ["[DIR] [--base-url PATH]"]


@app.command("static", cls=_StaticCommand)
def static_command(
    ctx: typer.Context,
    folder: Annotated[
        Path,
        typer.Argument(
            metavar="DIR", help="Folder to build the site in (default: site).", show_default=False
        ),
    ] = Path("site"),
    base_url: Annotated[
        str,
        typer.Option(
            "--base-url",
            metavar="PATH",
            help="Path the site is served under, e.g. /awful/ for a GitHub Pages project site.",
        ),
    ] = "/",
) -> None:
    """Build a static copy of the web app for hosting (read-only; never downloads data).

    [bold]awful static[/] builds the site in ./site, to serve from the root of a web
    server; [bold]awful static --base-url /awful/[/] builds it to serve from
    https://<user>.github.io/awful/. Every stored round is included.
    """
    import time

    from awful.static import StaticError, build

    state: State = ctx.obj
    if not state.db_path.exists():
        err_console.print(f"[bold red]✗[/] No database at {_home_relative(state.db_path)}.")
        err_console.print("[dim]  Run [bold]awful update[/bold] (or ./setup.sh) first.[/dim]")
        raise typer.Exit(1)
    started = time.monotonic()
    try:
        with console.status("Consulting the engines…") as status:
            result = build(
                state.db_path,
                folder,
                base_url,
                on_round=lambda year, number: status.update(f"Building {year} round {number}…"),
            )
    except StaticError as exc:
        err_console.print(f"[bold red]✗[/] {exc}")
        raise typer.Exit(1) from None
    except OSError as exc:
        err_console.print(f"[bold red]✗[/] Couldn't write the site to {_home_relative(folder)}.")
        err_console.print(f"[dim]  {_reason(exc)}[/dim]")
        raise typer.Exit(1) from None
    seasons = f"{result.seasons} season{'s' if result.seasons != 1 else ''}"
    console.print(
        f"[green]✓[/] Built the site in [bold]{_home_relative(folder)}[/bold]:"
        f" {seasons}, {result.rounds} rounds, {result.bytes / 1_000_000:.1f} MB"
        f" in {time.monotonic() - started:.1f}s."
    )
    if base_url.strip("/ ") == "":
        where = _home_relative(folder)
        console.print(
            f"[dim]  Preview it with [bold]python3 -m http.server -d {where}[/bold].[/dim]"
        )


def _open_when_ready(url: str, host: str, port: int) -> None:
    """Open `url` in the browser once something is listening on host:port (in the background)."""
    import socket
    import threading
    import time
    import webbrowser

    def wait_and_open() -> None:
        for _ in range(100):  # about ten seconds
            try:
                with socket.create_connection((host, port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)
        webbrowser.open(url)

    threading.Thread(target=wait_and_open, daemon=True).start()


def run() -> None:
    """Console entry point: `app`, with a tidy message on Ctrl-C."""
    try:
        app()
    except KeyboardInterrupt:
        _interrupted()
    except SystemExit as exc:
        if exc.code == 130:  # typer turns Ctrl-C into a silent exit 130
            _interrupted()
        raise


def _interrupted() -> None:
    err_console.print("\n[yellow]⚠[/] Interrupted — anything already downloaded has been saved.")
    raise SystemExit(130)
