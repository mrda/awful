# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Command-line interface for awful."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from rich.console import Console
from rich.markup import escape
from typer.core import TyperCommand, TyperGroup

from awful import __version__, db, gauntlet, odds
from awful.config import USER_ENV_VAR, awful_user, default_db_path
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
from awful.predicted import ladder_after
from awful.render import (
    calendar_view,
    consensus_view,
    day_and_time,
    engines_view,
    explain_view,
    gauntlet_view,
    grounds_view,
    percent,
    post_view,
    results_view,
    retune_view,
    round_view,
    streak_view,
    table_view,
    team_results_view,
)
from awful.results import season_results, total
from awful.roundinfo import RoundInfo, after_label, display_name, round_info, tipped_label
from awful.rounds import Round, get_round, round_to_show, season_year
from awful.social import (
    DEFAULT_PLATFORM,
    PLATFORMS,
    Post,
    SocialError,
    TippedGame,
    account,
    predictions_post,
    score_post,
)
from awful.squiggle import SquiggleClient, Team
from awful.streak import streak
from awful.sync import SyncResult, sync


class _CleanHelp:
    """Hide typer's "<bool>" type label on the built-in --help option.

    The pyright ignores on this file's command classes: typer passes a typer.Context, but
    types its methods with its own private copy of click's Context.
    """

    def get_help_option(self, ctx: typer.Context):  # type: ignore[no-untyped-def]
        option = super().get_help_option(ctx)  # type: ignore[misc]
        if option is not None:
            option.metavar = ""
        return option


class _Command(_CleanHelp, TyperCommand):  # pyright: ignore[reportIncompatibleMethodOverride]
    pass


class _Group(_CleanHelp, TyperGroup):  # pyright: ignore[reportIncompatibleMethodOverride]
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


def _client() -> SquiggleClient:
    return SquiggleClient()


def _format_time(when: datetime) -> str:
    local = when.astimezone()
    return local.strftime("%-d %b %Y, %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def _updated_note(last: datetime | None, now: datetime | None = None) -> str:
    """When the data was last updated from Squiggle, for plain `awful` (which never checks).

    `last` is only recorded once a download finishes, so None means the first one didn't.
    """
    if last is None:
        return (
            "[yellow]⚠[/] Some seasons are missing: the first download didn't finish.\n"
            "[dim]  Run [bold]awful update[/bold] to resume it.[/dim]"
        )
    days = ((now or datetime.now(UTC)).astimezone().date() - last.astimezone().date()).days
    ago = "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"
    date = last.astimezone().strftime("%-d %b %Y")
    return (
        f"[dim]Data last updated {ago} ({date}) · run [bold]awful update[/bold] to refresh.[/dim]"
    )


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


def _missing_user() -> NoReturn:
    """Explain that awful needs the user's email address before contacting Squiggle
    (SPEC R12), then exit."""
    given = os.environ.get(USER_ENV_VAR, "").strip()
    err_console.print("[bold red]✗[/] awful needs your email address to download AFL data.")
    if given:
        err_console.print(f"[dim]  {USER_ENV_VAR} is set, but not to an email address.[/dim]")
    err_console.print(
        "[dim]  It's sent to Squiggle so they can contact you if something goes wrong.[/dim]"
    )
    err_console.print(
        f'[dim]  Set it with [bold]export {USER_ENV_VAR}="you@example.com"[/bold], or put it '
        "in a [bold].awful_user[/bold] file in this folder.[/dim]"
    )
    raise typer.Exit(1)


def _report_no_data() -> NoReturn:
    """Plain `awful` with nothing stored: say how to get the data (it never downloads)."""
    err_console.print("[bold red]✗[/] No AFL data yet.")
    err_console.print("[dim]  Run [bold]./setup.sh[/bold] to install the bundled data,[/dim]")
    err_console.print("[dim]  or [bold]awful update[/bold] to download it from Squiggle.[/dim]")
    raise typer.Exit(1)


def _report_offline(conn: sqlite3.Connection, result: SyncResult) -> None:
    """Explain a failed sync; exit if there's nothing local to fall back on (SPEC R11)."""
    if db.is_empty(conn):
        err_console.print("[bold red]✗[/] Couldn't download AFL data.")
        err_console.print(f"[dim]  {escape(result.error or '')}[/dim]")
        err_console.print("[dim]  Check your connection, then run [bold]awful update[/bold].[/dim]")
        raise typer.Exit(1)
    last = db.last_sync(conn)
    since = f"last updated {_format_time(last)}" if last else "may be incomplete"
    err_console.print(f"[yellow]⚠[/] Stale data — couldn't update from Squiggle; {since}.")
    err_console.print(f"[dim]  {escape(result.error or '')}.[/dim]")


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
    with closing(conn), _database_errors(state.db_path):
        yield conn


@contextmanager
def _database_errors(path: Path) -> Iterator[None]:
    """Report a database that opened but then failed: read-only, locked or damaged."""
    try:
        yield
    except sqlite3.Error as exc:
        err_console.print(f"[bold red]✗[/] Couldn't use the database at {_home_relative(path)}.")
        err_console.print(f"[dim]  {_reason(exc)}[/dim]")
        raise typer.Exit(1) from None


def _reason(exc: Exception) -> str:
    """A short, human description of what went wrong, as rich markup."""
    text = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
    return escape(text[:1].upper() + text[1:] + ("" if text.endswith(".") else "."))


def _teams(conn: sqlite3.Connection) -> dict[int, Team]:
    return {t.id: t for t in db.teams(conn)}


def _show_round(conn: sqlite3.Connection, rnd: Round) -> None:
    engines = load_engines(conn)
    predictions = predict_games(engines, rnd.games)
    names = [e.name for e in engines]
    weights = consensus_weights(conn, at=round_start(rnd.games))
    console.print(round_view(rnd, _teams(conn), console, predictions, names, weights))


def _home_relative(path: Path) -> str:
    """`path` with ~ for the home folder, as rich markup (so any [ in it is escaped)."""
    return escape(str(path).replace(str(Path.home()), "~", 1))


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
    ctx.obj = State(db_path=db_path or default_db_path())
    if ctx.invoked_subcommand is None:
        # Checked before opening, which would create an empty database.
        if not ctx.obj.db_path.exists():
            _report_no_data()
        with _open(ctx) as conn:
            # Only `awful update` contacts Squiggle (R2); plain `awful` shows what's stored.
            if db.is_empty(conn):
                _report_no_data()
            rnd = round_to_show(conn)
            if rnd is None:  # off-season with no fixture yet: show engine history (R5)
                _show_engines(conn)
            else:
                _show_round(conn, rnd)
            console.print()
            console.print(_updated_note(db.last_sync(conn)))


@app.command(cls=_Command)
def update(ctx: typer.Context) -> None:
    """Fetch new fixture and results data.

    Needs your email address in [bold]AWFUL_USER[/] (or a [bold].awful_user[/] file in this
    folder): awful sends it to Squiggle so they can contact you if something goes wrong.
    """
    if awful_user() is None:
        _missing_user()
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


@app.command("update-odds", cls=_Command)
def update_odds(ctx: typer.Context) -> None:
    """Fetch betting odds for the Tipping Odds engine.

    The first run imports past seasons' odds once, from AusSportsBetting. Every run then
    takes a new snapshot of the odds for games not yet started, from The Odds API, which
    needs a free key in [bold]AWFUL_ODDS_API_KEY[/] (or a [bold].the-odds-api-key.txt[/]
    file in this folder). Past odds are kept in
    [bold]odds-historical.db[/] and current odds in [bold]odds.db[/],
    beside the game data, which this never changes. They're for your own use only.
    """
    state: State = ctx.obj
    game_db = state.db_path
    if not game_db.exists():
        err_console.print(f"[bold red]✗[/] No database at {_home_relative(game_db)}.")
        err_console.print("[dim]  Run [bold]awful update[/bold] first.[/dim]")
        raise typer.Exit(1)
    path = odds.historical_db_path(game_db)
    try:
        with odds.read_games(game_db) as games:
            empty = db.is_empty(games)
        if empty:  # nothing to match odds with
            err_console.print("[bold red]✗[/] No AFL data yet.")
            err_console.print("[dim]  Run [bold]awful update[/bold] first.[/dim]")
            raise typer.Exit(1)
        with closing(odds.connect(path)) as past, odds.read_games(game_db) as games:
            if not odds.history_imported(past):
                with console.status("Importing past seasons' odds (once)…"):
                    history = odds.import_history(past, games, odds.download_history())
                console.print(
                    f"[green]✓[/] Past odds · {_format_years(history.years)} · "
                    f"{history.games:,} games"
                )
                if history.unmatched:
                    console.print(
                        f"[yellow]⚠[/] {len(history.unmatched)} games in the spreadsheet "
                        f"didn't match a stored game, e.g. {escape(history.unmatched[0])}."
                    )
            key = odds.api_key()
            if key is None:
                console.print("[yellow]⚠[/] No current odds: you need a key for The Odds API.")
                console.print(f"[dim]  Get a free one at [bold]{odds.API_KEY_URL}[/bold][/dim]")
                console.print(
                    f"[dim]  Then save it in [bold]{odds.API_KEY_FILE}[/bold] here, or set "
                    f"[bold]{odds.API_KEY_ENV_VAR}[/bold].[/dim]"
                )
                return
            path = odds.odds_db_path(game_db)
            with console.status("Fetching current odds…"), closing(odds.connect(path)) as current:
                events, credits = odds.fetch_live(key)
                live = odds.store_live(current, games, events)
    except odds.OddsError as exc:
        err_console.print(f"[bold red]✗[/] {escape(str(exc))}.")
        raise typer.Exit(1) from None
    except (OSError, sqlite3.Error) as exc:
        err_console.print(
            f"[bold red]✗[/] Couldn't use the odds database at {_home_relative(path)}."
        )
        err_console.print(f"[dim]  {_reason(exc)}[/dim]")
        raise typer.Exit(1) from None
    left = f" · {credits} credits left this month" if credits else ""
    if live.unmatched:
        count = len(live.unmatched)
        unmatched = (
            f"[yellow]⚠[/] {count} game{'s' if count != 1 else ''} with odds "
            f"{'aren' if count != 1 else 'isn'}'t in the fixture yet, "
            f"e.g. {escape(live.unmatched[0])}. Run [bold]awful update[/bold] and try again."
        )
    else:
        unmatched = None
    if not live.games:
        if unmatched:
            console.print(f"{unmatched}{left}")
        else:
            console.print(f"[green]✓[/] No upcoming games have odds yet{left}")
        return
    changes = []
    if live.moved:
        changes.append(f"{live.moved} moved")
    if live.tips_changed:
        changes.append(f"{live.tips_changed} new favourite{'s' if live.tips_changed != 1 else ''}")
    detail = f" ({', '.join(changes)})" if changes else ""
    console.print(
        f"[green]✓[/] Current odds · {odds.describe_rounds(live.rounds)} · "
        f"{live.games} game{'s' if live.games != 1 else ''}{detail}{left}"
    )
    if unmatched:
        console.print(unmatched)


class _RoundCommand(_Command):
    """Show the usage as `[YEAR] ROUND` rather than typer's default rendering."""

    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["[YEAR] ROUND"]


class _GauntletCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["YEAR | [YEAR] ROUND"]


MAX_ROUND = 99  # a lone number above this is a year

# `[YEAR] ROUND`: one number is the round, two are the year and the round. Both are
# optional to click, which fills them in order (so a lone number lands in the first);
# _find_round reports a missing ROUND itself, so the error names the right argument.
RoundYearArg = Annotated[
    int | None,
    typer.Argument(
        metavar="YEAR",
        show_default=False,
        min=0,
        max=9999,
        help="Season, e.g. 2021 [dim](optional: the current season)[/]",
    ),
]
RoundNumberArg = Annotated[
    int | None,
    typer.Argument(
        metavar="ROUND",
        show_default=False,
        min=0,
        max=MAX_ROUND,
        help="Round number [dim](required; 0 is the Opening Round)[/]",
    ),
]


@app.command("round", cls=_RoundCommand)
def round_(
    ctx: typer.Context,
    first: RoundYearArg = None,
    second: RoundNumberArg = None,
) -> None:
    """Show a round and its predictions.

    [bold]awful round 6[/] shows round 6 of the current season;
    [bold]awful round 2021 6[/] shows round 6 of 2021. Round 0 is the Opening Round.
    """
    with _open(ctx) as conn:
        rnd = _find_round(ctx, conn, first, second)
        _show_round(conn, rnd)


def _find_round(
    ctx: typer.Context, conn: sqlite3.Connection, first: int | None, second: int | None
) -> Round:
    """The round `[YEAR] ROUND` names: without YEAR, in the season being shown."""
    if first is None:
        ctx.fail("Missing argument 'ROUND'.")
    if second is not None:
        year, number = first, second
    elif first > MAX_ROUND:
        ctx.fail(f"{first} is a year, so add a round, e.g. '{ctx.command_path} {first} 1'.")
    else:
        number = first
        showing = round_to_show(conn)
        year = showing.year if showing else season_year()
    rnd = get_round(conn, year, number)
    if rnd is None:
        _report_missing_round(conn, year, number)
    return rnd


@app.command("streak", cls=_RoundCommand)
def streak_(
    ctx: typer.Context,
    first: RoundYearArg = None,
    second: RoundNumberArg = None,
) -> None:
    """Show a round's safest games, for streak tipping.

    Without betting odds: the games awful is 100% sure of. With odds (see
    [bold]awful update-odds[/]): the games awful is at least 90% sure of where the
    bookmakers' favourite is $1.20 or shorter. It also keeps the season's running total
    of tips right in a row; at zero, the next game to start is a free hit.
    [bold]awful streak 6[/] uses round 6 of the current season; [bold]awful streak 2021 6[/]
    round 6 of 2021.
    """
    with _open(ctx) as conn:
        rnd = _find_round(ctx, conn, first, second)
        console.print(streak_view(streak(conn, rnd), console))


@app.command("gauntlet", cls=_GauntletCommand)
def gauntlet_(
    ctx: typer.Context,
    first: RoundYearArg = None,
    second: RoundNumberArg = None,
) -> None:
    """Show the team to pick in a round of a Gauntlet, and the plan ahead.

    In a Gauntlet you pick one team to win each round, and each team once only; a pick
    that doesn't win knocks you out. It covers the last rounds of the season, one for each
    team. awful plans every round left at once, so good teams aren't used up too early.
    [bold]awful gauntlet 9[/] uses round 9 of the current season; [bold]awful gauntlet 2026 9[/]
    round 9 of 2026; and [bold]awful gauntlet 2027[/] the round 2027 is up to.
    """
    with _open(ctx) as conn:
        if first is not None and first > MAX_ROUND and second is None:  # a year alone
            season = gauntlet.season(conn, first)
            if season is None:
                _report_missing_round(conn, first)
            view = max(season.start, season.current)
        else:
            rnd = _find_round(ctx, conn, first, second)
            season = gauntlet.season(conn, rnd.year)
            view = season and next(
                (i for i, r in enumerate(season.rounds) if r.number == rnd.number), None
            )
        if season is None or view is None:
            err_console.print("[bold red]✗[/] A Gauntlet has only home-and-away rounds.")
            raise typer.Exit(1)
        console.print(gauntlet_view(season, view, _teams(conn)))


def _report_missing_round(
    conn: sqlite3.Connection, year: int, number: int | None = None
) -> NoReturn:
    years = db.stored_years(conn)
    what = "season" if number is None else f"round {number}"
    err_console.print(f"[bold red]✗[/] No {year} {what} in the local data.")
    if years and year not in years:
        err_console.print(
            f"[dim]  awful keeps the last 10 completed seasons; "
            f"stored: {_format_years(years)}.[/dim]"
        )
    raise typer.Exit(1)


class _LadderCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["[YEAR [ROUND]]"]


@app.command("ladder", cls=_LadderCommand)
def ladder_command(
    ctx: typer.Context,
    year: Annotated[
        int | None, typer.Argument(metavar="YEAR", show_default=False, min=0, max=9999)
    ] = None,
    number: Annotated[
        int | None, typer.Argument(metavar="ROUND", show_default=False, min=0, max=99)
    ] = None,
) -> None:
    """Show the premiership ladder for a season.

    [bold]awful ladder[/] shows this year's ladder; [bold]awful ladder 2021[/] shows the ladder
    at the end of the 2021 home-and-away season; [bold]awful ladder 2021 6[/] shows it
    after round 6. For a round with games still to play, the table is predicted,
    the same as the web page's: those games count as wins for the team awful tips.
    """
    if year is None:
        year = season_year()
    with _open(ctx) as conn:
        rnd = None
        label = "final"
        if number is not None:
            rnd = get_round(conn, year, number)
            if rnd is None:
                _report_missing_round(conn, year, number)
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
                # Under way: the ladder after the latest round with a result (R25).
                latest = max(played, key=lambda g: (g.round, g.start))
                rnd = get_round(conn, year, latest.round)
        if rnd is None:
            entries, predicted = ladder(conn, year), False
        else:
            # Games still to play up to this round count as the consensus tips them, the
            # same as the web page's Ladder pop-up (R36).
            after = ladder_after(conn, year, rnd.number, rnd.games)
            entries, predicted = after.entries, after.predicted
            label = after_label(rnd.name) + (tipped_label(after.tipped) if predicted else "")
        console.print(table_view(year, label, entries, _teams(conn), console, predicted))


def _report_missing_season(conn: sqlite3.Connection, year: int) -> NoReturn:
    years = db.stored_years(conn)
    err_console.print(f"[bold red]✗[/] No {year} season in the local data.")
    if years:
        err_console.print(
            f"[dim]  awful keeps the last 10 completed seasons; "
            f"stored: {_format_years(years)}.[/dim]"
        )
    raise typer.Exit(1)


social_app = typer.Typer(
    cls=_Group,
    help="Share awful's tips on social media.",
    no_args_is_help=True,
    rich_markup_mode="rich",
)
app.add_typer(social_app, name="social")


def _tipped_round(conn: sqlite3.Connection, rnd: Round) -> RoundInfo:
    """A round with awful's tips as they stood when it began."""
    engines = load_engines(conn)
    return round_info(
        rnd,
        _teams(conn),
        predict_games(engines, rnd.games),
        [e.name for e in engines],
        consensus_weights(conn, at=round_start(rnd.games)),
    )


def _report_social(exc: SocialError) -> NoReturn:
    err_console.print(f"[bold red]✗[/] {escape(str(exc))}")
    for line in exc.hint.splitlines():
        err_console.print(f"[dim]  {escape(line)}[/dim]")
    raise typer.Exit(1)


def _has_started(rnd: Round) -> bool:
    return any(g.complete or g.start <= datetime.now(UTC) for g in rnd.games)


class _SocialCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["[YEAR] ROUND [--post PLATFORM]"]


class _PredictCommand(_SocialCommand):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:
        return ["[YEAR] ROUND [--post PLATFORM [--force]]"]


PostOption = Annotated[
    str | None,
    typer.Option(
        "--post",
        metavar="PLATFORM",
        show_default=False,
        help=f"Post it, straight away, to: {', '.join(PLATFORMS)}.",
    ),
]


def _platform(name: str | None) -> str | None:
    """The platform named by --post, or exit if awful can't post there."""
    if name is None or name.casefold() in PLATFORMS:
        return name and name.casefold()
    err_console.print(f"[bold red]✗[/] awful can't post to {escape(repr(name))}.")
    err_console.print(f"[dim]  It can post to: {', '.join(PLATFORMS)}.[/dim]")
    raise typer.Exit(1)


@social_app.command("predict", cls=_PredictCommand)
def social_predict(
    ctx: typer.Context,
    first: RoundYearArg = None,
    second: RoundNumberArg = None,
    post_to: PostOption = None,
    force: Annotated[
        bool, typer.Option("--force", help="Post it even if the round has started.")
    ] = False,
) -> None:
    """Show the post of awful's tips for a round, or post it with --post.

    [bold]awful social predict 2027 1[/] shows the post for round 1 of 2027, and saves
    its picture as awful-2027-round-1.png in the current folder for you to check.
    [bold]awful social predict 2027 1 --post bluesky[/] posts it, with the account in
    socials.yaml in the current folder. Once the round has started, that needs
    [bold]--force[/] too.
    """
    platform = _platform(post_to)
    with _open(ctx) as conn:
        rnd = _find_round(ctx, conn, first, second)
        started = _has_started(rnd)
        if platform and started and not force:
            err_console.print(
                f"[bold red]✗[/] {escape(rnd.name)}, {rnd.year} has started, "
                "so awful won't post predictions for it."
            )
            err_console.print(
                f"[dim]  To post how the tips went: [bold]awful social score {rnd.year} "
                f"{rnd.number} --post {platform}[/bold][/dim]"
            )
            err_console.print(
                "[dim]  To post the predictions anyway, add [bold]--force[/bold].[/dim]"
            )
            raise typer.Exit(1)
        info = _tipped_round(conn, rnd)
    try:
        post = predictions_post(info)
    except SocialError as exc:
        _report_social(exc)
    if platform:
        _send(platform, post)
        return
    _preview(post, f"awful-{rnd.year}-round-{rnd.number}.png")
    if started:
        console.print("[yellow]![/] This round has started, so posting it needs --force.")
    _say_how_to_post("predict", rnd, " --force" if started else "")


@social_app.command("score", cls=_SocialCommand)
def social_score(
    ctx: typer.Context,
    first: RoundYearArg = None,
    second: RoundNumberArg = None,
    post_to: PostOption = None,
) -> None:
    """Show the post marking awful's tips against the results, or post it with --post.

    [bold]awful social score 2026 1[/] shows how round 1 of 2026 went: a tick or cross for
    each game, and the margin awful tipped crossed out with the real one beside it. Its
    picture is saved as awful-2026-round-1-results.png in the current folder.
    [bold]awful social score 2026 1 --post bluesky[/] posts it, with the account in
    socials.yaml in the current folder.
    """
    platform = _platform(post_to)
    with _open(ctx) as conn:
        rnd = _find_round(ctx, conn, first, second)
        info = _tipped_round(conn, rnd)
    try:
        post, games = score_post(info)
    except SocialError as exc:
        _report_social(exc)
    if platform:
        _send(platform, post, games)
        return
    _preview(post, f"awful-{rnd.year}-round-{rnd.number}-results.png", games)
    _say_how_to_post("score", rnd)


def _preview(post: Post, name: str, marked: list[TippedGame] | None = None) -> None:
    """Show a post and save its picture as `name` in the current folder."""
    path = Path(name)
    try:
        path.write_bytes(post.picture.png)
    except OSError as exc:
        err_console.print(f"[bold red]✗[/] Couldn't write {_home_relative(path)}.")
        err_console.print(f"[dim]  {_reason(exc)}[/dim]")
        raise typer.Exit(1) from None
    console.print(post_view(post, marked))
    console.print(f"[green]✓[/] Saved the picture as [bold]{_home_relative(path)}[/bold].")


def _say_how_to_post(command: str, rnd: Round, extra: str = "") -> None:
    console.print(
        f"[dim]  Not posted. To post it: [bold]awful social {command} {rnd.year} {rnd.number} "
        f"--post {DEFAULT_PLATFORM}{extra}[/bold][/dim]"
    )


def _send(name: str, post: Post, marked: list[TippedGame] | None = None) -> None:
    """Post to the platform `name`, and show what was posted and where."""
    platform = PLATFORMS[name]
    try:
        details = account(name)
        with console.status(f"Posting to {platform.label}…"):
            url = platform.send(details, post)
    except SocialError as exc:
        _report_social(exc)
    console.print(post_view(post, marked))
    console.print(f"[green]✓[/] Posted to {platform.label} as {escape(details.username)}:")
    console.print(f"  {escape(url)}", soft_wrap=True)


def _show_engines(conn: sqlite3.Connection) -> None:
    with console.status("Scoring engines…") as status:
        result = evaluate(
            conn,
            on_season=lambda y: status.update(f"Scoring engines · {y}"),
            walk_forward=True,
            on_step=lambda text: status.update(f"{text}…"),
        )
    console.print(engines_view(result, consensus_weights(conn), console))


@app.command("results", cls=_Command)
def results_command(ctx: typer.Context) -> None:
    """Show how often awful tipped the winner, season by season.

    Counts the consensus tip in every played home-and-away game of each stored season,
    with the weights in force at the time. Draws count as correct. Best Tipper is the
    best tipping record we could find for each season, to compare awful with.
    """
    with _open(ctx) as conn, console.status("Scoring awful's tips…"):
        seasons = season_results(conn)
        best = db.best_tipping(conn)
    console.print(results_view(seasons, total(seasons), best, console))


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
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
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
        classes = engine_classes(conn)
        found = None if name is None else find_engine(name, conn)
    if name is not None:
        if found is None:
            err_console.print(f"[bold red]✗[/] No engine called {escape(repr(name))}.")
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
    custom = set(db.engine_weights(conn)) & {c.name for c in engine_classes(conn)}
    descriptions = {c.name: c.description for c in engine_classes(conn)}
    console.print(consensus_view(consensus_weights(conn), custom, descriptions))


@consensus_app.callback(invoke_without_command=True)
def consensus_show(ctx: typer.Context) -> None:
    """Show each engine's share of the consensus."""
    if ctx.invoked_subcommand is None:
        with _open(ctx) as conn:
            _show_consensus(conn)


def _parse_rating(conn: sqlite3.Connection, text: str) -> tuple[str, float]:
    name, sep, value = text.rpartition("=")
    engine = find_engine(name.strip(), conn) if sep else None
    if engine is None:
        if sep and (known_engine := find_engine(name.strip())) is not None:
            # Only Tipping Odds: a share for it now would count for nothing.
            raise typer.BadParameter(
                f"{known_engine.name} has no betting odds to use yet; run awful update-odds first"
            )
        known = ", ".join(f'"{c.name}"' for c in engine_classes(conn))
        raise typer.BadParameter(f"{text!r} — expected ENGINE=PERCENT; engines: {known}")
    try:
        weight = float(value.strip().removesuffix("%"))
    except ValueError:
        raise typer.BadParameter(f"{text!r} — {value!r} isn't a number") from None
    if not 0 <= weight <= 100:
        raise typer.BadParameter(f"{text!r} — percentages must be between 0 and 100")
    return engine.name, weight


class _SetCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["ENGINE=PERCENT..."]


def _hidden_weights(conn: sqlite3.Connection) -> dict[str, float]:
    """Saved weights of engines that can't tip at the moment (Tipping Odds without its
    odds), which saving new weights drops."""
    available = {c.name for c in engine_classes(conn)}
    known = {c.name for c in engine_classes()}
    return {
        name: weight
        for name, weight in db.engine_weights(conn).items()
        if weight and name in known - available
    }


def _report_dropped(weights: dict[str, float]) -> None:
    for name, weight in weights.items():  # only ever Tipping Odds
        console.print(
            f"[yellow]⚠[/] {name}' saved {percent(weight)} was dropped: "
            "there are no betting odds to use."
        )
        console.print("[dim]  Run [bold]awful update-odds[/bold], then set its share again.[/dim]")


WEIGHT_TOLERANCE = 1e-6  # how far from 100% a total may be, for decimals that don't add exactly


def _rebalance(current: dict[str, float], updates: dict[str, float]) -> dict[str, float]:
    """Apply `updates`, scaling the engines not mentioned so the total is 100%.

    Unmentioned engines keep their proportions to each other (or share equally if they
    all have no weight). If every engine is mentioned, nothing is adjusted.
    """
    others = [name for name in current if name not in updates]
    remaining = 100 - sum(updates.values())
    if abs(remaining) < WEIGHT_TOLERANCE:  # e.g. 0.4 + 32.2 + 67.4 is a hair over 100
        remaining = 0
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
    with _open(ctx) as conn:
        updates = dict(_parse_rating(conn, r) for r in ratings)
        current = consensus_weights(conn)
        weights = _rebalance(current, updates)
        given = sum(updates.values())
        # Over 100% there's nothing left to scale the others to: report what was asked for.
        total = given if given > 100 + WEIGHT_TOLERANCE else sum(weights.values())
        if abs(total - 100) > WEIGHT_TOLERANCE:
            err_console.print(
                f"[bold red]✗[/] Weights must total 100%, but these come to {total:g}%."
            )
            raise typer.Exit(1)
        dropped = _hidden_weights(conn)
        change_weights(conn, weights)
        console.print("[green]✓[/] Consensus weights saved")
        adjusted = [n for n in weights if n not in updates and weights[n] != current[n]]
        if adjusted:
            names = ", ".join(f"{n} to {percent(weights[n])}" for n in adjusted)
            console.print(f"[dim]  Adjusted {names} so the total is 100%.[/dim]")
        _report_dropped(dropped)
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
    seed: Annotated[int, typer.Option(min=0, help="Seeds the random starts, so runs repeat.")] = 0,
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
        most = 100 // len(current)
        if minimum > most:
            err_console.print(
                f"[bold red]✗[/] {len(current)} engines can't each have at least {minimum}%."
            )
            err_console.print(f"[dim]  Use [bold]--min {most}[/bold] or less.[/dim]")
            raise typer.Exit(1)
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
        dropped = _hidden_weights(conn)
        if apply:
            try:
                change_weights(conn, {n: float(w) for n, w in outcome.best.weights.items()})
            except sqlite3.Error:
                console.print(retune_view(outcome, saved=False))  # the search took a while
                raise
        console.print(retune_view(outcome, saved=apply))
        if apply:
            _report_dropped(dropped)
            console.print()
            _show_consensus(conn)


class _CalendarCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["[YEAR] [--output FILE]"]


@app.command("calendar", cls=_CalendarCommand)
def calendar_command(
    ctx: typer.Context,
    year: Annotated[
        int | None, typer.Argument(metavar="YEAR", show_default=False, min=0, max=9999)
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            metavar="FILE",
            show_default=False,
            help="File to write (default: awful-YEAR.ics in the current folder).",
        ),
    ] = None,
) -> None:
    """Make a calendar file of tipping reminders, to import into Google Calendar.

    There's one entry for each round still to come, at 8am on the last workday
    (Monday to Friday) before the day of its first game, in this computer's time
    zone. Rounds are left out until the AFL sets their dates.

    [bold]awful calendar 2027[/] writes awful-2027.ics. Run it again once more dates are
    set and it writes awful-2027-2.ics, with only the rounds added since. Apple
    Calendar and Outlook can import them too.
    """
    from awful.calendar_file import (
        calendar_text,
        earlier_files,
        next_file,
        rounds_in,
        season_reminders,
    )

    now = datetime.now(UTC)
    with _open(ctx) as conn:
        if year is None:
            upcoming = round_to_show(conn, now)
            year = upcoming.year if upcoming else season_year(now)
        if year not in db.stored_years(conn):
            if year >= season_year(now):
                _report_no_fixture(year, season_year(now))
            _report_missing_season(conn, year)
        found = season_reminders(conn, year, now)
        teams = _teams(conn)
    again = f"[bold]awful update[/bold], then [bold]awful calendar {year}[/bold] again"
    if not found.reminders:
        console.print(f"No {year} rounds to add to your calendar.")
        if found.undated:
            console.print(
                f"[dim]  No dates yet: {escape(_round_list(found.undated))}. "
                f"Once they're set, run {again}.[/dim]"
            )
        return
    path = output or Path(f"awful-{year}.ics")
    try:
        earlier = earlier_files(path)
        have = rounds_in(earlier, year)
        new = [r for r in found.reminders if r.number not in have]
        moved = [r for r in found.reminders if have.get(r.number, r.start) != r.start]
        if new:
            path = next_file(path, earlier)
            with path.open("x", encoding="utf-8", newline="") as file:  # never overwrite
                file.write(calendar_text(new, teams, now))
    except OSError as exc:
        err_console.print(f"[bold red]✗[/] Couldn't write {_home_relative(path)}.")
        err_console.print(f"[dim]  {_reason(exc)}[/dim]")
        raise typer.Exit(1) from None
    if new:
        console.print(calendar_view(year, new, console))
        entries = f"{len(new)} entr{'ies' if len(new) != 1 else 'y'}"
        console.print(f"\n[green]✓[/] Wrote {entries} to [bold]{_home_relative(path)}[/bold].")
    else:
        console.print(f"No more {year} rounds to add to your calendar.")
    if before := [r.name for r in found.reminders if r.number in have]:
        files = ", ".join(_home_relative(file) for file in earlier)
        console.print(f"[dim]  Already in {files}: {escape(_round_list(before))}.[/dim]")
    for r in moved:
        console.print(
            f"[yellow]![/] {escape(r.name)} has moved, so change its entry in your calendar: "
            f"[bold]{day_and_time(r.start)}[/bold], not "
            f"{day_and_time(have[r.number].astimezone(r.start.tzinfo))}."
        )
    if found.undated:
        console.print(
            f"[yellow]![/] No dates yet, so left out: {escape(_round_list(found.undated))}."
        )
        console.print(f"[dim]  Once they're set, run {again}.[/dim]")
    if not new:
        return
    console.print(
        "[dim]  To add them to Google Calendar, on a computer: Settings → Import & export → "
        "Import. A calendar of their own keeps them easy to manage.[/dim]"
    )


def _report_no_fixture(year: int, this_year: int) -> NoReturn:
    """A season still to come that isn't stored. awful update fetches this year's fixture
    and next year's, so anything later has to wait."""
    err_console.print(f"[bold red]✗[/] No {year} fixture in the local data yet.")
    if year <= this_year + 1:
        hint = "If the AFL has released it, [bold]awful update[/bold] will fetch it."
    else:
        hint = f"[bold]awful update[/bold] can fetch it from {year - 1}, once the AFL releases it."
    err_console.print(f"[dim]  {hint}[/dim]")
    raise typer.Exit(1)


def _round_list(names: list[str]) -> str:
    """Round names in order, with runs of numbered rounds shortened: "Rounds 17–24"."""
    parts: list[str] = []
    run: list[int] = []

    def flush() -> None:
        if len(run) == 1:
            parts.append(f"Round {run[0]}")
        elif run:
            parts.append(f"Rounds {run[0]}–{run[-1]}")
        run.clear()

    for name in names:
        word, _, number = name.partition(" ")
        if word == "Round" and number.isdigit():
            if run and int(number) != run[-1] + 1:
                flush()
            run.append(int(number))
        else:
            flush()
            parts.append(name)
    flush()
    return ", ".join(parts)


class _GroundsCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["[TEAM]"]


def _find_team(teams: list[Team], text: str) -> Team | None:
    """A club by name, abbreviation or the start of its name, ignoring case.

    Exits, naming the clubs, if `text` starts several clubs' names."""
    wanted = text.strip().casefold()
    for team in teams:
        if wanted in (n.casefold() for n in (team.name, team.abbrev, display_name(team.name))):
            return team
    matches = [
        t
        for t in teams
        if any(n.casefold().startswith(wanted) for n in (t.name, display_name(t.name)))
    ]
    if wanted and len(matches) > 1:
        names = ", ".join(display_name(t.name) for t in matches)
        err_console.print(f"[bold red]✗[/] {escape(repr(text))} could be any of: {names}.")
        raise typer.Exit(1)
    return matches[0] if len(matches) == 1 else None


class _TeamCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["TEAM [YEAR]"]


@app.command("team", cls=_TeamCommand)
def team_command(
    ctx: typer.Context,
    team: Annotated[str, typer.Argument(metavar="TEAM", show_default=False)],
    year: Annotated[
        int | None, typer.Argument(metavar="YEAR", show_default=False, min=0, max=9999)
    ] = None,
) -> None:
    """Show one team's season, round by round.

    Each round's game and score, awful's tip (ticked or crossed once played), the result
    and the team's ladder position after the round. Positions for rounds with games still
    to play are predicted, as [bold]awful ladder[/] predicts them.

    [bold]awful team adelaide[/] shows this season; [bold]awful team GEE 2021[/] shows
    Geelong's 2021. A team is a name, its start or an abbreviation.
    """
    from awful.team_results import team_results

    if year is None:
        year = season_year()
    with _open(ctx) as conn:
        if year not in db.stored_years(conn):
            _report_missing_season(conn, year)
        with console.status(f"Following {year}…"):
            seasons = team_results(conn, year)
        found = _find_team(seasons.teams, team)
        if found is None:
            err_console.print(
                f"[bold red]✗[/] No team called {escape(repr(team))} played in {year}."
            )
            names = ", ".join(t.name for t in seasons.teams)
            if names:
                err_console.print(f"[dim]  Teams: {names}.[/dim]")
            raise typer.Exit(1)
        view = team_results_view(year, found, seasons.rounds[found.id], _teams(conn), console)
        console.print(view)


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
                err_console.print(
                    f"[bold red]✗[/] No club called {escape(repr(team))} has home grounds."
                )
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
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        with socket.create_server((host, port), family=family):
            pass
    except OSError:
        err_console.print(f"[bold red]✗[/] Couldn't listen on {escape(host)}:{port}.")
        err_console.print("[dim]  Something else may be using it. Try [bold]--port[/bold].[/dim]")
        raise typer.Exit(1) from None
    # Where this machine reaches it: "::" listens on IPv6 only, so not at 127.0.0.1.
    url_host = {"": "127.0.0.1", "0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)

    def url(name: str) -> str:
        return f"http://[{name}]:{port}" if ":" in name else f"http://{name}:{port}"

    console.print(f"[green]✓[/] awful is serving at [bold]{escape(url(host))}[/bold]")
    console.print("[dim]  Press Ctrl-C to stop.[/dim]")
    if open_browser:
        _open_when_ready(url(url_host), url_host, port)
    uvicorn.run(
        create_app(state.db_path), host=host, port=port, log_level="warning", access_log=False
    )


class _StaticCommand(_Command):
    def collect_usage_pieces(self, ctx: typer.Context) -> list[str]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return ["[DIR] [--base-url PATH] [--goatcounter URL]"]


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
    goatcounter: Annotated[
        str,
        typer.Option(
            "--goatcounter",
            metavar="URL",
            help="Count page views with GoatCounter, e.g. https://example.goatcounter.com/"
            " (default: no analytics).",
            show_default=False,
        ),
    ] = "",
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
        with (
            _database_errors(state.db_path),
            console.status("Consulting the engines…") as status,
        ):
            result = build(
                state.db_path,
                folder,
                base_url,
                goatcounter=goatcounter,
                on_round=lambda year, number: status.update(f"Building {year} round {number}…"),
            )
    except StaticError as exc:
        err_console.print(f"[bold red]✗[/] {escape(str(exc))}")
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
