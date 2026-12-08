# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""rich views for the terminal."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from rich.console import Console, Group, RenderableType
from rich.measure import Measurement
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from awful.engines import Prediction, consensus
from awful.evaluation import CONSENSUS, Evaluation, Score
from awful.ladder import LadderEntry
from awful.rounds import Round
from awful.squiggle import Game, Team
from awful.venues import zone

# Palette: every view draws from these so colour means the same thing everywhere.
ACCENT = "cyan"  # titles, highlights, live games
GOOD = "green"  # correct tips, best results, success
BAD = "red"  # wrong tips, errors
WARN = "yellow"  # warnings
TRACK = "grey30"  # unfilled part of bars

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


def _is_live(game: Game) -> bool:
    return 0 < game.complete < 100


def _score(game: Game) -> Text:
    if _is_live(game):
        return Text(f"{game.hscore}–{game.ascore}", style=ACCENT)
    if not game.is_complete:
        return Text("v", style="dim")
    return Text(f"{game.hscore}–{game.ascore}", style="bold")


def _result(game: Game, teams: dict[int, Team]) -> Text:
    """e.g. "SYD by 63" or "Draw"; "live" while in progress; blank before the game."""
    if _is_live(game):
        return Text("live", style=f"italic {ACCENT}")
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
    if prediction is None:  # the engine abstained
        return Text("–", style="dim")
    team = teams.get(prediction.winner_id)
    tip = Text(team.abbrev if team else "?", style="bold" if strong else "")
    if prediction.margin is not None:
        tip.append(f" by {round(prediction.margin)}", style="" if strong else "dim")
    correct = prediction.is_correct(game)
    if correct is not None:
        tip.append(" ")
        tip.append(*(("✓", GOOD) if correct else ("✗", BAD)))
    return tip


def _consensus(
    game: Game,
    tips: dict[str, Prediction],
    teams: dict[int, Team],
    weights: dict[str, float] | None,
) -> tuple[Text, Text]:
    """The consensus tip, and the share of engine weight behind it (blank for one engine)."""
    combined = consensus(game.hteam_id, tips, weights) if game.hteam_id is not None else None
    if combined is None:
        return Text(), Text()
    support = f"{combined.support:.0%}" if combined.engines > 1 else ""
    return _tip(game, combined, teams), Text(support, style="dim")


ENGINE_INDENT = "  "


def _round_table(
    rnd: Round,
    teams: dict[int, Team],
    predictions: dict[int, dict[str, Prediction]],
    engine_names: list[str],
    weights: dict[str, float] | None,
    *,
    show_venue: bool,
    short: bool,
    show_result: bool,
) -> Table:
    show_result = show_result and any(g.is_complete or _is_live(g) for g in rnd.games)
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
        tip, support = _consensus(game, tips, teams, weights)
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
    weights: dict[str, float] | None = None,
) -> RenderableType:
    """A round's games with the engines' consensus tip, and each engine's tip beneath (R6).

    The layout degrades to fit the terminal: first the venue is dropped, then team names
    are abbreviated, then the result column goes (scores and ✓/✗ still show the outcome).
    Engines are listed by consensus weight, heaviest first (ties keep their given order).
    """
    if weights is not None and engine_names:
        engine_names = sorted(engine_names, key=lambda name: -weights.get(name, 0.0))
    title = _round_title(rnd)
    layouts = [
        {"show_venue": True, "short": False, "show_result": True},
        {"show_venue": False, "short": False, "show_result": True},
        {"show_venue": False, "short": True, "show_result": True},
        {"show_venue": False, "short": True, "show_result": False},
    ]
    unbounded = console.options.update_width(10_000)
    for layout in layouts:
        table = _round_table(rnd, teams, predictions or {}, engine_names or [], weights, **layout)
        if Measurement.get(console, unbounded, table).maximum <= console.width:
            break
    parts: list[RenderableType] = [title, Text(), table]
    tally = _round_tally(rnd, predictions or {}, engine_names or [], weights)
    if tally is not None:
        parts += [Text(), tally]
    return Group(*parts)


def _round_title(rnd: Round) -> Text:
    """e.g. "2021 · Round 6   9 games · Fri 23 – Sun 25 Apr · all played"."""
    title = Text(f"{rnd.year} · {rnd.name}", style=f"bold {ACCENT}")
    first, last = _local(rnd.games[0]), _local(rnd.games[-1])
    if first.month == last.month:
        span = f"{first:%a %-d} – {last:%a %-d %b}"
    else:
        span = f"{first:%a %-d %b} – {last:%a %-d %b}"
    played = sum(g.is_complete for g in rnd.games)
    games = len(rnd.games)
    status = (
        "next season"
        if rnd.off_season
        else "all played"
        if played == games
        else f"{played} of {games} played"
        if played
        else ""
    )
    details = [f"{games} game{'s' if games != 1 else ''}", span, status]
    title.append("   " + " · ".join(d for d in details if d), style="dim")
    return title


def _round_tally(
    rnd: Round,
    predictions: dict[int, dict[str, Prediction]],
    engine_names: list[str],
    weights: dict[str, float] | None,
) -> _Flow | None:
    """How the consensus and each engine tipped the round's played games."""
    played = [g for g in rnd.games if g.is_complete and g.id in predictions]
    if not played or not engine_names:
        return None
    # name -> [correct, tipped], in display order even if an engine's first tip is late
    counts: dict[str, list[int]] = {name: [0, 0] for name in ("Consensus", *engine_names)}
    for game in played:
        tips = predictions[game.id]
        combined = consensus(game.hteam_id, tips, weights) if game.hteam_id else None
        for name, tip in (("Consensus", combined), *((n, tips.get(n)) for n in engine_names)):
            if tip is not None:
                counts[name][0] += bool(tip.is_correct(game))
                counts[name][1] += 1
    counts = {name: count for name, count in counts.items() if count[1]}
    best = max(correct / tipped for correct, tipped in counts.values())
    items = [Text("Tips this round", style="dim")]
    for name, (correct, tipped) in counts.items():
        item = Text(f"{name} ", style="bold" if name == "Consensus" else "")
        item.append(f"{correct}/{tipped}", style=f"bold {GOOD}" if correct / tipped >= best else "")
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
    best = best_of(evaluation.overall)
    for name in evaluation.names:
        score = evaluation.overall[name]
        error = score.mean_margin_error
        if error is None:
            error_cell = Text("–", style="dim")
        else:
            error_cell = Text(f"{error:.1f}" if compact else f"{error:.1f} pts")
        table.add_row(
            Text(name, style="bold"),
            Text("–" if name == CONSENSUS else percent(weights.get(name, 0)), style="dim"),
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


def table_view(
    year: int, label: str, entries: list[LadderEntry], teams: dict[int, Team], console: Console
) -> RenderableType:
    """The premiership table (SPEC R25); `label` is e.g. "after Round 6" or "final"."""
    title = Text(f"{year} · Premiership table", style=f"bold {ACCENT}")
    title.append(f"   {label}", style="dim")
    for scores, short in ((True, False), (False, False), (False, True)):
        table = _ladder_table(entries, teams, scores, short)
        if _fits(console, table):
            break
    return Group(title, Text(), table)


def _ladder_table(
    entries: list[LadderEntry], teams: dict[int, Team], scores: bool, short: bool
) -> Table:
    """`scores`: show points for and against; `short`: abbreviate team names."""
    table = Table(box=None, pad_edge=False, padding=(0, 1), header_style="dim")
    table.add_column("", justify="right", style="dim", no_wrap=True)
    table.add_column("Team", no_wrap=True)
    headers = ["P", "W", "L", "D"] + (["For", "Agst"] if scores else []) + ["%", "Pts"]
    for header in headers:
        table.add_column(header, justify="right", no_wrap=True)
    for e in entries:
        team = teams.get(e.team_id)
        name = (team.abbrev if short else display_name(team.name)) if team else e.team
        for_against = [f"{e.points_for:,}", f"{e.points_against:,}"] if scores else []
        pct = f"{e.percentage:.1f}" if e.played and e.points_against else "–"
        table.add_row(
            str(e.position),
            Text(name, style="bold"),
            str(e.played),
            str(e.wins),
            str(e.losses),
            str(e.draws),
            *for_against,
            pct,
            Text(str(e.points), style="bold"),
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
