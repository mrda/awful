# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""rich views for the terminal."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import TYPE_CHECKING

from rich.box import ROUNDED
from rich.console import Console, Group, RenderableType
from rich.measure import Measurement
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from awful import gauntlet
from awful.calendar_file import Reminder
from awful.engines import Prediction
from awful.engines.tipping_odds import SHORT_PRICE, note_parts
from awful.evaluation import CONSENSUS, WALK_FORWARD, Evaluation, Score
from awful.grounds import Fit
from awful.ladder import LadderEntry
from awful.results import SeasonResult
from awful.roundinfo import (
    GameInfo,
    RoundInfo,
    TallyEntry,
    Tip,
    display_name,
    round_info,
    time_parts,
)
from awful.rounds import Round
from awful.social import Post, TippedGame
from awful.squiggle import Game, Team
from awful.streak import StreakRound
from awful.streak_run import STREAK_SUPPORT, shown_percent
from awful.team_results import TeamRound

if TYPE_CHECKING:  # numpy is only loaded when `awful retune` runs
    from awful.retune import Outcome

# Palette: every view draws from these so colour means the same thing everywhere.
ACCENT = "cyan"  # titles, highlights, live games
GOOD = "green"  # correct tips, best results, success
BAD = "red"  # wrong tips, errors
WARN = "yellow"  # warnings
TRACK = "grey30"  # unfilled part of bars


def _whole(value: float) -> int:
    """`value` to a whole number, halves up, as the web page rounds (round() goes to even)."""
    return math.floor(value + 0.5)


def _time(game: Game) -> Text:
    """Start time in the ground's local time, e.g. "7:30pm AEDT" or "2pm AEST"."""
    time, zone_name = time_parts(game)
    return Text.assemble(time, " ", (zone_name, "dim"))


def _team(info: GameInfo, *, home: bool, short: bool) -> Text:
    game = info.game
    team = info.home if home else info.away
    team_id = game.hteam_id if home else game.ateam_id
    if team is None:
        name = "TBC"
    else:
        name = team.abbrev if short else display_name(team.name)
    if game.is_complete and not game.is_draw:
        return Text(name, style="bold" if game.winner_id == team_id else "dim")
    return Text(name)


def _score(info: GameInfo, *, goals: bool = True) -> list[Text]:
    """The score cells: with `goals`, three ("9.11 (65)", "–", "15.14 (104)") so the
    dashes line up down the round; without, one ("65–104"). "v" before the game."""
    game = info.game
    upcoming = info.status == "upcoming"
    style = ACCENT if info.status == "live" else "bold"
    if not goals:
        if upcoming:
            return [Text("v", style="dim")]
        return [Text(f"{game.hscore}–{game.ascore}", style=style)]
    if upcoming:
        return [Text(), Text("v", style="dim"), Text()]
    shots = game.goals_behinds
    if shots is None:
        return [
            Text(str(game.hscore), style=style),
            Text("–", style=style),
            Text(str(game.ascore), style=style),
        ]
    (hg, hb), (ag, ab) = shots

    def side(goals: int, behinds: int, points: int) -> Text:
        text = Text(f"{goals}.{behinds} ", style=style)
        text.stylize("not bold", 0, len(text) - 1)
        text.append(f"({points})")
        return text

    return [side(hg, hb, game.hscore), Text("–", style=style), side(ag, ab, game.ascore)]


def _result(info: GameInfo) -> Text:
    """e.g. "SYD by 63" or "Draw"; "live" while in progress; blank before the game."""
    if info.status == "live":
        return Text("live", style=f"italic {ACCENT}")
    if info.status == "upcoming":
        return Text()
    if info.is_draw:
        return Text("Draw", style="italic")
    abbrev = info.winner.abbrev if info.winner else "?"
    return Text.assemble((abbrev, "bold"), f" by {info.margin}")


def _tip(tip: Tip, *, strong: bool = True) -> Text:
    """A tip like "SYD by 12", marked right or wrong once the game is played.

    Consensus tips are `strong` (bold); individual engine tips are lighter.
    """
    text = Text(tip.winner.abbrev if tip.winner else "?", style="bold" if strong else "")
    if tip.margin is not None:
        text.append(f" by {_whole(tip.margin)}", style="" if strong else "dim")
    if tip.correct is not None:
        text.append(" ")
        text.append(*(("✓", GOOD) if tip.correct else ("✗", BAD)))
    return text


ENGINE_INDENT = "  "


def _round_table(
    info: RoundInfo,
    *,
    show_venue: bool,
    short: bool,
    show_result: bool,
    goals: bool = True,
) -> Table:
    engine_names = info.engine_names
    show_result = show_result and any(g.status != "upcoming" for g in info.games)
    # Goals and behinds only when some game has them: older databases may have none.
    goals = goals and any(g.game.goals_behinds is not None for g in info.games)
    table = Table(
        box=None,
        show_header=bool(engine_names),
        header_style="dim",
        pad_edge=False,
        padding=(0, 1),
    )
    table.add_column(no_wrap=True, min_width=11)
    table.add_column(justify="right", no_wrap=True)
    if goals:
        table.add_column(justify="right", no_wrap=True)
        table.add_column(justify="center", no_wrap=True)
        table.add_column(no_wrap=True)
    else:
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
        game: GameInfo | None = None,
    ) -> None:
        cells: list[Text] = [first]
        if game is None:
            cells += [Text()] * (5 if goals else 3)
        else:
            cells += [
                _team(game, home=True, short=short),
                *_score(game, goals=goals),
                _team(game, home=False, short=short),
            ]
        if show_result:
            cells.append(_result(game) if game else Text())
        if engine_names:
            cells += [tip or Text(), support or Text()]
        if show_venue:
            cells.append(Text(game.game.venue) if game else Text())
        table.add_row(*cells)

    day = None
    for g in info.games:
        if g.day != day:
            if day is not None:
                table.add_row()
            day = g.day
            table.add_row(Text(day, style="bold"))
        elif g.engines:
            table.add_row()  # breathing room between games with engine lines
        if g.consensus is None:
            tip, support = Text(), Text()
        else:
            tip = _tip(g.consensus)
            support = Text(
                f"{shown_percent(g.consensus_support)}%" if g.consensus_support is not None else "",
                style="dim",
            )
        row(
            _time(g.game) if g.confirmed else Text(g.time, style="dim"),
            game=g,
            tip=tip,
            support=support,
        )
        for line in g.engines:
            engine_tip = (
                _tip(line.tip, strong=False) if line.tip is not None else Text("–", style="dim")
            )
            label = Text(ENGINE_INDENT + line.name, style="dim")
            if line.note:
                label.append("  ")
                for text, short_price in note_parts(line.note):
                    label.append(text, style="bold not dim" if short_price else "dim italic")
            row(
                label,
                tip=Text(ENGINE_INDENT) + engine_tip,
            )
    return table


def round_view(
    rnd: Round,
    teams: dict[int, Team],
    console: Console,
    predictions: dict[int, dict[str, Prediction]] | None = None,
    engine_names: list[str] | None = None,
    weights: dict[str, float] | None = None,
) -> RenderableType:
    """A round's games with the engines' consensus tip, and each engine's tip beneath (R6).

    Played games show "G.B (P)" scores, e.g. "9.11 (65) – 15.14 (104)". The layout
    degrades to fit the terminal: first the venue is dropped, then team names are
    abbreviated, then scores drop their goals and behinds, then the result column goes
    (scores and ✓/✗ still show the outcome).
    Engines are listed by consensus weight, heaviest first (ties keep their given order).
    """
    info = round_info(rnd, teams, predictions, engine_names, weights)
    title = _round_title(info)
    layouts = [
        {"show_venue": True, "short": False, "show_result": True},
        {"show_venue": False, "short": False, "show_result": True},
        {"show_venue": False, "short": True, "show_result": True},
        {"show_venue": False, "short": True, "show_result": True, "goals": False},
        {"show_venue": False, "short": True, "show_result": False, "goals": False},
    ]
    table = _first_fitting(console, (_round_table(info, **layout) for layout in layouts))
    parts: list[RenderableType] = [title, Text(), table]
    if info.tally:
        parts += [Text(), _tally_view(info.tally)]
    return Group(*parts)


def _round_title(info: RoundInfo) -> Text:
    """e.g. "2021 · Round 6   9 games · Fri 23 – Sun 25 Apr · all played"."""
    title = Text(f"{info.year} · {info.name}", style=f"bold {ACCENT}")
    games = info.total
    status = (
        "next season"
        if info.off_season
        else "all played"
        if info.played == games
        else f"{info.played} of {games} played"
        if info.played
        else ""
    )
    details = [f"{games} game{'s' if games != 1 else ''}", info.span, status]
    title.append("   " + " · ".join(d for d in details if d), style="dim")
    return title


def _tally_view(tally: list[TallyEntry]) -> _Flow:
    """How the consensus and each engine tipped the round's played games."""
    items = [Text("Tips this round", style="dim")]
    for entry in tally:
        item = Text(f"{entry.name} ", style="bold" if entry.name == "Consensus" else "")
        item.append(f"{entry.correct}/{entry.tipped}", style=f"bold {GOOD}" if entry.best else "")
        items.append(item)
    return _Flow(items)


class _Flow:
    """Lays items out left to right, wrapping between (never within) items."""

    def __init__(self, items: list[Text], gap: int = 3) -> None:
        self.items, self.gap = items, gap

    def __rich_console__(self, console: Console, options):
        line = Text()
        for item in self.items:
            if line and line.cell_len + self.gap + item.cell_len > options.max_width:
                yield line
                line = Text()
            if line:
                line.append(" " * self.gap)
            line.append_text(item)
        yield line


def _bar(share: float, width: int = 20) -> Text:
    filled = round(share * width)
    return Text.assemble(("━" * filled, ACCENT), ("─" * (width - filled), TRACK))


def percent(value: float) -> str:
    """A weight, e.g. "25%" or "12.5%". Accuracies use one decimal place always."""
    return f"{value:.1f}%".replace(".0%", "%")


def _hints(*rows: tuple[str, str, str]) -> Table:
    """Aligned "Label  command" lines, each with an optional dim note underneath."""
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim", no_wrap=True)
    grid.add_column(overflow="fold")
    for label, command, note in rows:
        grid.add_row(label, command)
        if note:
            grid.add_row("", Text(note, style="dim"))
    return grid


def consensus_view(
    weights: dict[str, float], custom: set[str], descriptions: dict[str, str]
) -> RenderableType:
    """How much each engine counts towards the consensus (SPEC R20)."""
    total = sum(weights.values())
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("Engine", no_wrap=True, style="bold")
    table.add_column("Weight", justify="right", no_wrap=True)
    table.add_column("", no_wrap=True)
    table.add_column("", style="dim", no_wrap=True)
    for name, weight in weights.items():
        share = weight / total if total else 0.0
        table.add_row(name, percent(weight), _bar(share), "custom" if name in custom else "default")

    parts: list[RenderableType] = [Text("Consensus weights", style=f"bold {ACCENT}"), Text(), table]
    if abs(total - 100) > 1e-6:
        parts += [
            Text(),
            Text(
                f"⚠ Weights total {percent(total)}; each engine's share is scaled to fit.",
                style=WARN,
            ),
        ]
    first = next(iter(weights), "Ladder")
    parts += [
        Text(),
        _hints(
            (
                "Change with",
                f'awful consensus set "{first}=60"',
                "The other engines rebalance to total 100%.",
            ),
            ("Reset with", "awful consensus reset", ""),
        ),
    ]
    return Group(*parts)


def _accuracy_cell(score: Score, best: float | None, sign: bool = True) -> Text:
    if score.accuracy is None:
        return Text("–", style="dim")
    text = f"{score.accuracy:.1%}" if sign else f"{100 * score.accuracy:.1f}"
    return Text(text, style=f"bold {GOOD}" if best is not None and score.accuracy >= best else "")


def _fitted(console: Console, build: Callable[[bool], Table]) -> Table:
    """The table at its natural width if that fits the terminal, else its compact form."""
    table = build(False)
    return table if _fits(console, table) else build(True)


def _fits(console: Console, table: Table) -> bool:
    """Whether `table` fits the terminal at its natural (unwrapped) width."""
    unbounded = console.options.update_width(10_000)
    return Measurement.get(console, unbounded, table).maximum <= console.width


def _first_fitting(console: Console, tables: Iterable[Table]) -> Table:
    """The first of `tables` that fits the terminal, else the last (the most compact)."""
    table = None
    for table in tables:
        if _fits(console, table):
            return table
    assert table is not None, "no layouts to try"
    return table


def _summary_table(
    evaluation: Evaluation,
    weights: dict[str, float],
    best_of: Callable[[dict[str, Score]], float | None],
    compact: bool,
) -> Table:
    """Overall record per engine. Compact: shorter headers for narrow terminals."""
    headers = (
        ["Engine", "Wt", "Tips", "Right", "Acc", "Error"]
        if compact
        else ["Engine", "Weight", "Tips", "Correct", "Accuracy", "Margin error"]
    )
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column(headers[0], no_wrap=True)
    for header in headers[1:]:
        table.add_column(header, justify="right", no_wrap=True)
    # Walk-forward covers fewer seasons, so its overall figure isn't ranked with the rest.
    best = best_of({n: s for n, s in evaluation.overall.items() if n != WALK_FORWARD})
    for name in evaluation.names:
        score = evaluation.overall[name]
        error = score.mean_margin_error
        if error is None:
            error_cell = Text("–", style="dim")
        else:
            error_cell = Text(f"{error:.1f}" if compact else f"{error:.1f} pts")
        table.add_row(
            Text(name, style="bold"),
            Text(
                "–" if name in (CONSENSUS, WALK_FORWARD) else percent(weights.get(name, 0)),
                style="dim",
            ),
            f"{score.tips:,}",
            f"{score.correct:,}",
            _accuracy_cell(score, best),
            error_cell,
        )
    return table


def _seasons_table(
    evaluation: Evaluation, best_of: Callable[[dict[str, Score]], float | None]
) -> Table:
    """Accuracy per season (rows) and engine (columns)."""
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("Season", no_wrap=True)
    for name in evaluation.names:
        table.add_column(name, justify="right", no_wrap=True)
    for year in evaluation.seasons:
        scores = evaluation.by_season[year]
        best = best_of(scores)
        table.add_row(
            Text(str(year), style="bold"), *(_accuracy_cell(scores[n], best) for n in scores)
        )
    return table


def _seasons_by_engine(
    evaluation: Evaluation,
    best_of: Callable[[dict[str, Score]], float | None],
    seasons: list[int],
) -> Table:
    """The narrow form: engines as rows, `seasons` as columns, and no % signs."""
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("", no_wrap=True)
    best = {year: best_of(evaluation.by_season[year]) for year in seasons}
    for year in seasons:
        table.add_column(str(year), justify="right", no_wrap=True)
    for name in evaluation.names:
        table.add_row(
            Text(name, style="bold"),
            *(
                _accuracy_cell(evaluation.by_season[year][name], best[year], sign=False)
                for year in seasons
            ),
        )
    return table


def engines_view(
    evaluation: Evaluation, weights: dict[str, float], console: Console
) -> RenderableType:
    """Each engine's tipping record over stored seasons (SPEC R9)."""
    if not evaluation.seasons:
        return Group(
            Text("Engine results", style=f"bold {ACCENT}"),
            Text(),
            Text("No completed games to score yet. Run awful update.", style="dim"),
        )
    first, last = evaluation.seasons[-1], evaluation.seasons[0]
    span = f"{first}–{last}" if first != last else str(first)
    games = evaluation.overall[CONSENSUS].games
    title = Text.assemble(
        ("Engine results", f"bold {ACCENT}"),
        ("  ·  ", "dim"),
        f"{games:,} home-and-away games, {span}",
    )

    def best_of(scores: dict[str, Score]) -> float | None:
        values = [s.accuracy for s in scores.values() if s.accuracy is not None]
        return max(values) if values else None

    summary = _fitted(
        console, lambda compact: _summary_table(evaluation, weights, best_of, compact)
    )
    seasons: Table = _seasons_table(evaluation, best_of)
    seasons_title, hidden = "Accuracy by season", 0
    if not _fits(console, seasons):
        # Turn the table on its side, then drop the oldest seasons until it fits.
        seasons_title += " (%)"
        shown = list(evaluation.seasons)
        seasons = _seasons_by_engine(evaluation, best_of, shown)
        while len(shown) > 1 and not _fits(console, seasons):
            shown.pop()
            seasons = _seasons_by_engine(evaluation, best_of, shown)
        hidden = len(evaluation.seasons) - len(shown)

    notes = [
        "Accuracy is the share of tips that were right; draws count as correct. "
        "Margin error is the average gap between the predicted and actual margin.",
        "Engines only see results from before each game. Engines that abstain (Travel, "
        "when both teams are local or both travel) are scored on the games they tipped. "
        "The consensus uses the current weights.",
    ]
    if evaluation.walk_forward_seasons:
        scored = evaluation.walk_forward_seasons
        since = f"{scored[-1]}" if len(scored) == 1 else f"{scored[-1]}–{scored[0]}"
        notes.append(
            f"Walk-forward is the consensus with each season's weights tuned only on the "
            f"seasons before it ({since}), so it never learns from the games it scores. "
            f"The tuning uses awful retune's defaults (every engine at least 3%, 20 random "
            f"starts, seed 0). Engine constants were chosen using every stored season."
        )
    return Group(
        title,
        Text(),
        summary,
        Text(),
        Text(seasons_title, style=f"bold {ACCENT}"),
        Text(),
        seasons,
        *(
            [
                Text(
                    f"Widen the terminal to see {hidden} older season{'s' * (hidden != 1)}.",
                    style="dim",
                )
            ]
            if hidden
            else []
        ),
        Text(),
        *(Text(note, style="dim") for note in notes),
    )


def grounds_view(fit: Fit, teams: dict[int, Team], console: Console) -> RenderableType:
    """What each club's home grounds are worth, as measured now (SPEC R42). `teams` are
    the clubs to show."""
    seasons = fit.seasons
    span = (
        "no results yet"
        if not seasons
        else f"seasons {seasons[0]}–{seasons[-1]}"
        if len(seasons) > 1
        else f"season {seasons[0]}"
    )
    title = Text.assemble(("Ground advantage", f"bold {ACCENT}"), ("  ·  ", "dim"), span)
    summary = Table.grid(padding=(0, 2))
    summary.add_column(style="dim", no_wrap=True)
    summary.add_column(justify="right", no_wrap=True)
    summary.add_column(style="dim")
    summary.add_row(
        "League edge", Text(f"{fit.league:+.1f} pts", style="bold"), "at one of your home grounds"
    )
    summary.add_row(
        "Travel edge",
        Text(f"{fit.travel:+.1f} pts", style="bold"),
        "at home in your region against a team that has travelled",
    )

    rows = [(team, fit.grounds(team.id)) for team in sorted(teams.values(), key=lambda t: t.name)]
    rows = [(team, grounds) for team, grounds in rows if grounds]
    # Bars share one scale across every club, even when only one is shown.
    top = max((fit.league + extra for extra in fit.extra.values()), default=0.0)

    def build(compact: bool) -> Table:
        table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
        table.add_column("Club", no_wrap=True, style="bold")
        table.add_column("Ground", no_wrap=True)
        table.add_column("Edge", justify="right", no_wrap=True)
        if not compact:
            table.add_column("", no_wrap=True)
        table.add_column("Games" if not compact else "G", justify="right", no_wrap=True)
        for team, grounds in rows:
            for i, (venue, edge, games) in enumerate(grounds):
                club = (team.abbrev if compact else display_name(team.name)) if i == 0 else ""
                cells: list[RenderableType] = [
                    club,
                    venue,
                    Text(f"{edge:+.1f}", style=GOOD if edge >= 2 else "dim"),
                ]
                if not compact:
                    cells.append(_bar(max(edge, 0.0) / top if top > 0 else 0.0, width=12))
                cells.append(Text(str(games), style="dim"))
                table.add_row(*cells)
        return table

    parts: list[RenderableType] = [title, Text(), summary, Text()]
    if rows:
        parts.append(_fitted(console, build))
    else:
        parts.append(Text("No home grounds measured yet. Run awful update.", style="dim"))
    parts += [
        Text(),
        Text(
            "Edge is what playing at that ground is worth to the club, in points, before "
            "travel. Games are its home games there in the window. Measured from stored "
            "results each time, so the figures follow the data as seasons are added.",
            style="dim",
        ),
    ]
    return Group(*parts)


def table_view(
    year: int,
    label: str,
    entries: list[LadderEntry],
    teams: dict[int, Team],
    console: Console,
    predicted: bool = False,
) -> RenderableType:
    """The premiership table (SPEC R25); `label` is e.g. "after Round 6" or "final".

    A `predicted` table (R36) counts games still to play as awful tips them. Those carry
    no scores, so it leaves out points for, against and percentage.
    """
    title = Text(
        f"{year} · {'Predicted' if predicted else 'Premiership'} table", style=f"bold {ACCENT}"
    )
    title.append(f"   {label}", style="dim")
    layouts = (
        ((False, False), (False, True))
        if predicted
        else ((True, False), (False, False), (False, True))
    )
    table = _first_fitting(
        console,
        (
            _ladder_table(entries, teams, scores, short, percentage=not predicted)
            for scores, short in layouts
        ),
    )
    parts: list[RenderableType] = [title]
    if predicted:
        parts.append(
            Text("Predicted: games still to play count as awful tips them.", style="dim italic")
        )
    return Group(*parts, Text(), table)


def _ladder_table(
    entries: list[LadderEntry],
    teams: dict[int, Team],
    scores: bool,
    short: bool,
    percentage: bool = True,
) -> Table:
    """`scores`: show points for and against; `short`: abbreviate team names;
    `percentage`: show the percentage column."""
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("", justify="right", style="dim", no_wrap=True)
    table.add_column("Team", no_wrap=True)
    headers = (
        ["P", "W", "L", "D"]
        + (["For", "Agst"] if scores else [])
        + (["%"] if percentage else [])
        + ["Pts"]
    )
    for header in headers:
        table.add_column(header, justify="right", no_wrap=True)
    for e in entries:
        team = teams.get(e.team_id)
        name = (team.abbrev if short else display_name(team.name)) if team else e.team
        for_against = [f"{e.points_for:,}", f"{e.points_against:,}"] if scores else []
        pct = (
            [f"{e.percentage:.1f}" if e.played and e.points_against else "–"] if percentage else []
        )
        table.add_row(
            str(e.position),
            Text(name, style="bold"),
            str(e.played),
            str(e.wins),
            str(e.losses),
            str(e.draws),
            *for_against,
            *pct,
            Text(str(e.points), style="bold"),
        )
    return table


def _ordinal(n: int) -> str:
    tail = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{tail}"


def team_results_view(
    year: int,
    team: Team,
    rounds: list[TeamRound],
    teams: dict[int, Team],
    console: Console,
) -> RenderableType:
    """One team's season, round by round (`awful team`, SPEC R51)."""
    title = Text(f"{year} · {display_name(team.name)}", style=f"bold {ACCENT}")
    played = [r for r in rounds if r.status == "played" and r.game is not None]
    wins = sum(1 for r in played if r.game and r.game.winner_id == team.id)
    draws = sum(1 for r in played if r.game and r.game.is_draw)
    losses = len(played) - wins - draws
    if played:
        title.append(f"   {wins}–{losses}" + (f"–{draws}" if draws else ""), style="dim")
    # Full names and goals.behinds; then abbreviations; then points only.
    for short, goals in ((False, True), (True, True), (True, False)):
        table = _team_results_table(team, rounds, teams, short=short, goals=goals)
        if _fits(console, table):
            break
    parts: list[RenderableType] = [title]
    tipped = [r for r in rounds if r.correct is not None]
    if tipped:
        right = sum(1 for r in tipped if r.correct)
        share = _whole(100 * right / len(tipped))
        line = Text(f"awful tipped {display_name(team.name)} correctly ")
        line.append(f"{share}%", style=f"bold {GOOD}")
        line.append(" of the time")
        games = f"{len(tipped)} game{'s' if len(tipped) != 1 else ''}"
        line.append(f"   {right} of {games}", style="dim")
        parts.append(line)
    parts += [Text(), table]
    if any(r.predicted for r in rounds):
        parts += [
            Text(),
            Text(
                "Ladder positions in italics are predicted: games still to play count as "
                "awful tips them.",
                style="dim italic",
            ),
        ]
    return Group(*parts)


def _team_results_table(
    team: Team,
    rounds: list[TeamRound],
    teams: dict[int, Team],
    *,
    short: bool,
    goals: bool,
) -> Table:
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("Rd", justify="right", style="dim", no_wrap=True)
    table.add_column("Home", no_wrap=True)
    table.add_column("Away", no_wrap=True)
    if goals:  # three columns, so the dashes line up
        table.add_column("Score", justify="right", no_wrap=True)
        table.add_column("", justify="center", no_wrap=True)
        table.add_column("", no_wrap=True)
    else:
        table.add_column("Score", justify="center", no_wrap=True)
    table.add_column("Tip", no_wrap=True)
    table.add_column("Result", no_wrap=True)
    table.add_column("Ladder", justify="right", no_wrap=True)
    table.add_column("", no_wrap=True)  # ▲ or ▼ when the team moved

    def name(team_id: int | None) -> Text:
        club = teams.get(team_id) if team_id is not None else None
        if club is None:
            return Text("?", style="dim")
        text = club.abbrev if short else display_name(club.name)
        return Text(text, style="bold" if club.id == team.id else "dim")

    def score(r: TeamRound) -> list[Text]:
        g = r.game
        assert g is not None
        if r.status == "upcoming":
            return [Text(), Text("v", style="dim"), Text()] if goals else [Text("v", style="dim")]
        style = ACCENT if r.status == "live" else ""
        if not goals:
            return [Text(f"{g.hscore}–{g.ascore}", style=style)]
        shots = g.goals_behinds
        if shots is None:
            home, away = str(g.hscore), str(g.ascore)
        else:
            (hg, hb), (ag, ab) = shots
            home, away = f"{hg}.{hb} ({g.hscore})", f"{ag}.{ab} ({g.ascore})"
        return [Text(home, style=style), Text("–", style="dim"), Text(away, style=style)]

    def tip(r: TeamRound) -> Text:
        if r.tip is None:
            return Text("–", style="dim")
        club = teams.get(r.tip.winner_id)
        text = Text(club.abbrev if club else "?")
        if r.tip.margin is not None:
            text.append(f" by {_whole(r.tip.margin)}", style="dim")
        if r.correct is not None:
            text.append(" ")
            text.append(*(("✓", GOOD) if r.correct else ("✗", BAD)))
        return text

    def result(r: TeamRound) -> Text:
        g = r.game
        assert g is not None
        if r.status == "upcoming":
            return Text("–", style="dim")
        if r.status == "live":
            return Text("Live", style=ACCENT)
        ours, theirs = (g.hscore, g.ascore) if g.hteam_id == team.id else (g.ascore, g.hscore)
        if ours == theirs:
            return Text("Drew", style="bold")
        won = ours > theirs
        return Text(
            f"{'Won' if won else 'Lost'} by {abs(ours - theirs)}", style=GOOD if won else BAD
        )

    previous: int | None = None

    def position(r: TeamRound) -> list[Text]:
        """The position, and an arrow if it moved since the round before."""
        nonlocal previous
        if r.position is None:
            return [Text("–", style="dim"), Text()]
        at = Text(_ordinal(r.position), style="italic dim" if r.predicted else "bold")
        move = Text()
        if previous is not None and r.position != previous:
            up = r.position < previous
            move = Text("▲" if up else "▼", style=GOOD if up else BAD)
        previous = r.position
        return [at, move]

    blank = 6 if goals else 4  # Away, the score's columns, Tip and Result
    for r in rounds:
        label = "OR" if r.name == "Opening Round" else r.name.removeprefix("Round ")
        if r.game is None:
            table.add_row(
                label,
                Text("Bye", style="dim italic"),
                *[Text() for _ in range(blank)],
                *position(r),
            )
            continue
        table.add_row(
            label,
            name(r.game.hteam_id),
            name(r.game.ateam_id),
            *score(r),
            tip(r),
            result(r),
            *position(r),
        )
    return table


def explain_view(
    engines: list[tuple[str, tuple[tuple[str, str], ...]]],
    weights: dict[str, float],
    consensus: tuple[tuple[str, str], ...] | None = None,
) -> RenderableType:
    """How each engine works (`awful engines explain`), heaviest consensus weight first.

    `engines` holds (name, explanation) pairs; `consensus`, if given, explains how the
    engines are combined.
    """
    total = sum(weights.values()) or 1.0
    parts: list[RenderableType] = []
    if consensus is not None:
        parts += [
            Text("How the engines work", style=f"bold {ACCENT}"),
            Text(
                "Each engine answers one question: for these two teams at this ground, who "
                "wins, and by how much? Engines only use results from before the game.",
                style="dim",
            ),
            Text(),
        ]
    ordered = sorted(engines, key=lambda e: -weights.get(e[0], 0.0))
    sections = [
        (name, f"{percent(100 * weights.get(name, 0.0) / total)} of the consensus", rows)
        for name, rows in ordered
    ]
    if consensus is not None:
        sections.append(("Consensus", "how the engines are combined", consensus))
    for i, (name, subtitle, rows) in enumerate(sections):
        if i:
            parts.append(Text())
        parts.append(Text.assemble((name, f"bold {ACCENT}"), ("  ·  " + subtitle, "dim")))
        grid = Table.grid(padding=(0, 2), pad_edge=False)
        grid.add_column(style="dim", no_wrap=True, min_width=8)
        grid.add_column(max_width=80)  # keep lines readable on wide terminals
        for heading, text in rows:
            grid.add_row(heading, text)
        parts.append(Padding(grid, (0, 0, 0, 2)))
    return Group(*parts)


def retune_view(outcome: Outcome, saved: bool = False) -> RenderableType:
    """What `awful retune` found: the best weights, how they score, and the held-out check
    (SPEC R37). `saved` says the new weights have just been stored."""
    first, last = outcome.years[0], outcome.years[-1]
    span = f"{first}–{last}" if first != last else str(first)
    title = Text.assemble(
        ("Retune", f"bold {ACCENT}"),
        ("  ·  ", "dim"),
        f"{outcome.games:,} home-and-away games, {span}",
    )

    shares = Table(box=None, pad_edge=False, padding=(0, 2), header_style="dim")
    shares.add_column("Engine", no_wrap=True)
    for header in ("Current", "Best", "Change"):
        shares.add_column(header, justify="right", no_wrap=True)
    for name, best in sorted(outcome.best.weights.items(), key=lambda item: -item[1]):
        now = outcome.current.weights.get(name, 0.0)
        change = best - now
        shares.add_row(
            name,
            percent(now),
            Text(percent(best), style="bold"),
            Text(
                "–" if change == 0 else f"{change:+g}",
                style="dim" if change == 0 else GOOD if change > 0 else BAD,
            ),
        )

    def row(table: Table, label: str, tipped: int, correct: int, error: float | None) -> None:
        table.add_row(
            label,
            f"{correct:,}",
            f"{100 * correct / tipped:.1f}%" if tipped else "–",
            f"{error:.1f} pts" if error is not None else "–",
        )

    def results(first_column: str) -> Table:
        table = Table(box=None, pad_edge=False, padding=(0, 2), header_style="dim")
        table.add_column(first_column, no_wrap=True)
        for header in ("Correct", "Accuracy", "Margin error"):
            table.add_column(header, justify="right", no_wrap=True)
        return table

    scores = results("Over every game")
    for label, result in (("Current weights", outcome.current), ("Best weights", outcome.best)):
        row(scores, label, result.tipped, result.correct, result.margin_error)

    parts: list[RenderableType] = [title, Text(), shares, Text(), scores]
    if outcome.checks:
        held = results("Held-out seasons")
        for check in outcome.checks:
            row(held, check.label, check.tipped, check.correct, check.margin_error)
        by_label = {check.label: check for check in outcome.checks}
        gain = by_label["Retuned"].correct - by_label["Current weights"].correct
        if gain > 0:
            verdict = Text(
                f"On seasons they hadn't seen, retuned weights tipped {gain} more "
                f"game{'s' if gain != 1 else ''} right than your current weights.",
                style=GOOD,
            )
        else:
            verdict = Text(
                "On seasons they hadn't seen, retuned weights did no better than your "
                "current weights, so the gain above may be chance.",
                style=WARN,
            )
        parts += [
            Text(),
            held,
            Text(),
            verdict,
            Text(
                "Each season is scored with weights tuned on the other seasons only.",
                style="dim",
            ),
        ]
    else:
        parts += [
            Text(),
            Text("Only one season is stored, so there is no held-out check.", style="dim"),
        ]
    if outcome.walk_forward:
        forward = results("Walk-forward")
        for check in outcome.walk_forward:
            row(forward, check.label, check.tipped, check.correct, check.margin_error)
        by_label = {check.label: check for check in outcome.walk_forward}
        gain = by_label["Retuned"].correct - by_label["Current weights"].correct
        years = outcome.walk_forward_years
        span = f"{years[0]}" if len(years) == 1 else f"{years[0]}–{years[-1]}"
        if gain > 0:
            verdict = Text(
                f"Tuned only on earlier seasons, retuning tipped {gain} more "
                f"game{'s' if gain != 1 else ''} right than your current weights.",
                style=GOOD,
            )
        else:
            verdict = Text(
                "Tuned only on earlier seasons, retuning did no better than your current weights.",
                style=WARN,
            )
        parts += [
            Text(),
            forward,
            Text(),
            verdict,
            Text(
                f"Seasons {span}, each scored with weights tuned on the seasons before it.",
                style="dim",
            ),
        ]
    parts.append(
        Text(
            f"Random starts used seed {outcome.seed}; repeat this run with --seed {outcome.seed}.",
            style="dim",
        )
    )
    parts.append(Text())
    if saved:
        parts.append(Text("✓ Saved as your consensus weights.", style=GOOD))
    else:
        parts.append(
            Text.assemble(
                "Nothing saved. Run ",
                ("awful retune --apply", "bold"),
                " to keep these weights.",
                style="dim",
            )
        )
    return Group(*parts)


def _marked_tips(games: list[TippedGame]) -> Table:
    """awful's tips gone over with a pen: ticks, crosses and corrected margins (R58)."""
    table = Table.grid(padding=(0, 2))
    table.add_column()
    table.add_column(no_wrap=True)
    table.add_column()
    for game in games:
        result = game.outcome
        assert result is not None, "only a played game is marked"
        pen = "green" if result.correct else "red"
        tip = Text(f"{display_name(game.winner.name)} by ")
        if game.spot_on:
            tip.append(str(game.margin))
        else:
            # The arrow is for terminals that can't cross text out.
            tip.append(str(game.margin), style="strike dim")
            tip.append(" → ", style="dim")
        if game.spot_on or result.winner is None or result.correct:
            written = f" {game.correction}" if game.spot_on else game.correction
        else:
            written = f"{display_name(result.winner.name)} by {result.margin}"
        tip.append(written, style=f"bold italic {pen}")
        table.add_row(
            Text(
                "draw" if result.winner is None else "✓" if result.correct else "✗",
                style=f"bold {pen}",
            ),
            Text(f"{game.home.abbrev} v {game.away.abbrev}", style="dim"),
            tip,
        )
    return table


def post_view(post: Post, marked: list[TippedGame] | None = None) -> RenderableType:
    """A social media post, as it will read (R57), with its picture's description or, for
    how a round's tips went (R58), the `marked` games the picture shows."""
    before, link, after = post.text.rpartition(post.link_text)
    text = Text.assemble(before, (link, f"underline {ACCENT}"), after)
    picture = Panel(
        Text(post.picture.description) if marked is None else _marked_tips(marked),
        box=ROUNDED,
        border_style="dim",
        padding=(0, 1),
        expand=False,
        title="Picture",
        title_align="left",
    )
    return Panel(
        Group(text, Text(), picture), box=ROUNDED, border_style="dim", padding=(1, 2), expand=False
    )


def day_and_time(moment: datetime) -> str:
    """A day and time in its own zone, e.g. "Wed 17 Mar, 7:30pm" or "Tue 16 Mar, 8am"."""
    clock = f"{moment:%I:%M%p}".lstrip("0").lower().replace(":00", "")
    return f"{moment:%a} {moment.day} {moment:%b}, {clock}"


def calendar_view(year: int, reminders: list[Reminder], console: Console) -> RenderableType:
    """The reminders written by `awful calendar` (SPEC R56)."""
    title = Text(f"{year} tipping reminders", style=f"bold {ACCENT}")

    for first_game in (True, False):  # the first game goes in a narrow terminal
        table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
        table.add_column("Round", no_wrap=True)
        table.add_column("Reminder", no_wrap=True)
        if first_game:
            table.add_column("First game", style="dim", no_wrap=True)
        for r in reminders:
            table.add_row(
                Text(r.name, style="bold"),
                day_and_time(r.start),
                *([day_and_time(r.bounce)] if first_game else []),
            )
        if _fits(console, table):
            break
    return Group(title, Text(), table)


def results_view(
    results: list[SeasonResult],
    overall: SeasonResult | None,
    best_tipping: dict[int, float],
    console: Console,
) -> RenderableType:
    """awful's tipping record, season by season (`awful results`, SPEC R44), beside the
    best anyone tipped each season (`best_tipping`, percentages by year, R55)."""
    title = Text("awful's tipping record", style=f"bold {ACCENT}")
    title.append("   home-and-away games", style="dim")
    if not results or overall is None:
        return Group(
            title,
            Text(),
            Text(
                "No played games to score yet. Run awful update to download results.",
                style="dim",
            ),
        )
    # In a narrow terminal the longer headings go first, then the bars, then the counts.
    long, short = ("Best Tipper", "Best Streak"), ("Best", "Streak")
    for (heading, streak), bars, counts in (
        (long, True, True),
        (short, True, True),
        (long, False, True),
        (short, False, True),
        (short, False, False),
    ):
        table = _results_table(results, overall, best_tipping, heading, streak, bars, counts)
        if _fits(console, table):
            break
    note = Text(
        "Each round counts the consensus tip awful showed at the time, with the weights in "
        f"force then. Draws count as correct. {heading} is the best tipping record we could "
        f"find for the season, so it's approximate. {streak} is the most Streak tips awful got "
        "right in a row, free hits included.",
        style="dim",
    )
    return Group(title, Text(), table, Text(), note)


def _results_table(
    results: list[SeasonResult],
    overall: SeasonResult,
    best_tipping: dict[int, float],
    heading: str,
    streak_heading: str,
    bars: bool,
    counts: bool,
) -> Table:
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("Season", no_wrap=True)
    table.add_column("awful", justify="right", no_wrap=True)
    table.add_column(heading, justify="right", no_wrap=True)
    table.add_column(streak_heading, justify="right", no_wrap=True)
    if bars:
        table.add_column("", no_wrap=True)

    # The best season is green and the worst red, as on the web. A season still being played
    # can be the best so far, but isn't called the worst.
    best = max(r.percentage for r in results)
    worst = min((r.percentage for r in results if not r.in_progress), default=None)

    def style(r: SeasonResult) -> str:
        if r.percentage == best:
            return f"bold {GOOD}"
        if not r.in_progress and r.percentage == worst:
            return f"bold {BAD}"
        return "bold"

    def tipped(r: SeasonResult, style: str) -> Text:
        """Correct tips, games and percentage together, e.g. "150 / 207  72.5%"."""
        if not counts:
            return Text(f"{r.percentage:.1f}%", style=style)
        return Text.assemble(
            (f"{r.correct:,} / {r.games:,}", "dim"), "  ", (f"{r.percentage:.1f}%", style)
        )

    for r in results:
        season = Text(str(r.year), style="bold")
        if r.in_progress:
            season.append(" so far", style="dim")
        top = best_tipping.get(r.year)
        table.add_row(
            season,
            tipped(r, style(r)),
            Text("–", style="dim") if top is None else f"{top:.1f}%",
            str(r.best_streak),
            *([_bar(r.percentage / 100)] if bars else []),
        )
    table.add_row()
    table.add_row(
        Text("All", style="bold"),
        tipped(overall, "bold"),
        "",
        str(overall.best_streak),
        *([_bar(overall.percentage / 100)] if bars else []),
    )
    return table


def _streak_team(team, winner_id: int | None, short: bool) -> Text:
    """A team in a Streak row: bold if awful tips it, dim if not."""
    label = team.abbrev if short else display_name(team.name)
    return Text(label, style="bold" if team.id == winner_id else "dim")


def _streak_table(streak: StreakRound, *, short: bool) -> Table:
    table = Table(box=None, pad_edge=False, padding=(0, 1), show_header=True, header_style="dim")
    table.add_column("Game", no_wrap=True)
    if streak.with_odds:
        table.add_column("Odds", justify="right", no_wrap=True)
    table.add_column("Sure", justify="right", no_wrap=True)
    table.add_column("", justify="center", no_wrap=True)
    free_hits = any(s.free_hit for s in streak.games)
    if free_hits:
        table.add_column("", no_wrap=True)
    for s in streak.games:
        g = s.info
        match = (
            _streak_team(g.home, s.winner_id, short)
            + Text(" v ", style="dim")
            + _streak_team(g.away, s.winner_id, short)
        )
        cells: list[Text] = [match]
        if streak.with_odds:
            o = s.odds
            prices = f"${o.home_price:.2f} v ${o.away_price:.2f}" if o else "–"
            cells.append(Text(prices, style="dim"))
        cells.append(Text(f"{s.sure}%", style="bold"))
        if s.correct is None:
            cells.append(Text())
        else:
            cells.append(
                Text("✓", style=f"bold {GOOD}") if s.correct else Text("✗", style=f"bold {BAD}")
            )
        if free_hits:
            cells.append(
                Text(("free" if short else "free hit") if s.free_hit else "", style=f"bold {WARN}")
            )
        table.add_row(*cells)
    return table


def _missing_odds(timing: str) -> Text:
    """Why Streak has nothing to go on: no betting odds for any of the round's games."""
    if timing == "past":
        return Text("No betting odds are stored for this round, so it has no Streak.", style="dim")
    if timing == "due":
        text = Text("⚠ ", style=f"bold {WARN}")
        text.append("No betting odds for this round yet. Run ")
        text.append("awful update-odds", style="bold")
        text.append(" to fetch them.")
        return text
    text = Text("No betting odds for this round yet. Bookmakers usually post them in the week ")
    text.append("before the round: run ")
    text.append("awful update-odds", style="bold")
    text.append(" then.")
    return text


def gauntlet_view(season: gauntlet.Season, view: int, teams: dict[int, Team]) -> RenderableType:
    """A round's Gauntlet pick and the plan around it (`awful gauntlet`, SPEC R56)."""
    rnd = season.rounds[view]
    title = Text(f"{season.year} · {rnd.name} · Gauntlet", style=f"bold {ACCENT}")
    picks = gauntlet.run(season, view)
    status = _gauntlet_status(season, view, picks, teams)
    parts: list[RenderableType] = [title, status, Text()]
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("Rd", justify="right", no_wrap=True)
    table.add_column("Pick")  # the only one to shrink: its text is cut, not wrapped
    table.add_column("Chance", justify="right", no_wrap=True)
    table.add_column("", no_wrap=True)
    for p in picks:
        table.add_row(*_gauntlet_row(season, p, p.index == view, teams))
    parts.append(table)
    gone = {p.team_id for p in picks if p.index <= view and not p.planned}
    planned = any(p.index == view and p.planned for p in picks) or view < season.start
    left = [teams[t].abbrev for t in season.team_ids if t not in gone]
    if left:
        label = "Teams not used yet: " if planned else "Teams left after this round: "
        parts += [Text(), Text.assemble((label, "dim"), ", ".join(left))]
    source = (
        "This round's chances come from the bookmakers' odds, where there are any; later ones "
        if season.with_odds
        else "Chances "
    )
    note = (
        "One team to win each round, each team once only; a draw or a loss knocks you out. "
        f"{source}come from awful's Scoring Shots ratings and the ground. Dimmed picks are "
        "planned, and may change as results come in."
    )
    return Group(*parts, Text(), Text(note, style="dim italic"))


def _gauntlet_status(
    season: gauntlet.Season, view: int, picks: list[gauntlet.Pick], teams: dict[int, Team]
) -> Text:
    """How awful's own run stands as of the round being shown."""
    if min(view, season.current) < season.start:
        return Text(f"Starts in {season.rounds[season.start].name}", style="dim")
    count, out = gauntlet.survived(picks)
    rounds = f"{count} round{'' if count == 1 else 's'}"
    if out is None:
        return Text.assemble(("Survived: ", "dim"), (rounds, f"bold {GOOD if count else 'dim'}"))
    text = Text.assemble(("Survived: ", "dim"), (rounds, "bold"))
    fixture = season.rounds[out.index].fixture(out.team_id)
    assert fixture is not None and out.team_id is not None  # it was played
    margin = abs(fixture.game.hscore - fixture.game.ascore)
    text.append(f" · out in {season.rounds[out.index].name}", style=f"bold {BAD}")
    result = f"lost by {margin}" if margin else "drew"
    text.append(f" ({display_name(teams[out.team_id].name)} {result})", style="dim")
    return text


def _gauntlet_row(
    season: gauntlet.Season, pick: gauntlet.Pick, here: bool, teams: dict[int, Team]
) -> list[Text]:
    rnd = season.rounds[pick.index]
    base = "bold" if here else "dim" if pick.planned else ""
    number = Text(f"▸ {rnd.number}" if here else str(rnd.number), style=base)
    fixture = rnd.fixture(pick.team_id)
    if fixture is None or pick.team_id is None:
        return [number, Text("No team left plays", style="dim"), Text(), Text()]
    g = fixture.game
    opponent = teams[(g.ateam_id if g.hteam_id == pick.team_id else g.hteam_id) or 0]
    match = Text(
        display_name(teams[pick.team_id].name), style=base, no_wrap=True, overflow="ellipsis"
    )
    match.append(f" v {opponent.abbrev}", style="dim")
    mark = Text()
    if pick.correct is not None:
        mark = Text("✓", style=f"bold {GOOD}") if pick.correct else Text("✗", style=f"bold {BAD}")
    return [number, match, Text(f"{_whole(pick.chance * 100)}%", style=base), mark]


def streak_view(streak: StreakRound, console: Console) -> RenderableType:
    """A round's safest games (`awful streak`, SPEC R54)."""
    title = Text(f"{streak.year} · {streak.name} · Streak", style=f"bold {ACCENT}")
    count = len(streak.games)
    title.append(f"   {count} game{'s' if count != 1 else ''}", style="dim")
    if not streak.played:
        when = "Current streak"
    elif streak.played < streak.size:
        when = f"Streak so far in {streak.name}"
    else:
        when = f"Streak after {streak.name}"
    running = Text.assemble(
        (f"{when}: ", "dim"), (str(streak.total), f"bold {GOOD if streak.total else 'dim'}")
    )
    if streak.with_odds:
        rule = (
            f"Games awful is at least {STREAK_SUPPORT:.0%} sure of where the bookmakers' "
            f"favourite is ${SHORT_PRICE:.2f} or shorter. awful's tip is in bold. Odds are "
            f"the latest fetched with awful update-odds."
        )
    else:
        rule = (
            "Games awful is 100% sure of: every engine with a say backs the same team. "
            "awful's tip is in bold."
        )
    rule += (
        " A wrong tip resets the streak to zero, and the first game to start after its final "
        "siren is a free hit, tipped however unsure awful is."
    )
    missing = [_missing_odds(streak.odds_timing), Text()] if streak.odds_missing else []
    if streak.odds_missing and not streak.games:
        body: RenderableType = missing.pop(0)
        missing = []
    elif not streak.games:
        body = Text("No game this round is that safe. Maybe sit this one out.", style="dim")
    else:
        for short in (False, True):
            body = _streak_table(streak, short=short)
            if _fits(console, body):
                break
    parts: list[RenderableType] = [
        title,
        running,
        Text(),
        *missing,
        body,
        Text(),
        Text(rule, style="dim italic"),
    ]
    if streak.odds_stale and not streak.odds_missing:
        warning = Text("⚠ ", style=f"bold {WARN}")
        warning.append("The odds for this round may be out of date. Run ")
        warning.append("awful update-odds", style="bold")
        warning.append(" to fetch the latest.")
        parts += [Text(), warning]
    return Group(*parts)
