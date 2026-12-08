# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""rich views for the terminal."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from rich.console import Console, Group, RenderableType
from rich.measure import Measurement
from rich.table import Table
from rich.text import Text

from awful.engines import Prediction, consensus
from awful.evaluation import CONSENSUS, Evaluation, Score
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
    if prediction is None:  # the engine abstained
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
        table = _round_table(rnd, teams, predictions or {}, engine_names or [], weights, **layout)
        if Measurement.get(console, unbounded, table).maximum <= console.width:
            break
    return Group(title, Text(), table)


def _bar(share: float, width: int = 20) -> Text:
    filled = round(share * width)
    return Text.assemble(("━" * filled, "cyan"), ("─" * (width - filled), "grey30"))


def _percent(value: float) -> str:
    return f"{value:.1f}%".replace(".0%", "%")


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
        table.add_row(
            name, _percent(weight), _bar(share), "custom" if name in custom else "default"
        )

    parts: list[RenderableType] = [Text("Consensus weights", style="bold"), Text(), table]
    if abs(total - 100) > 1e-6:
        parts += [
            Text(),
            Text(
                f"⚠ Weights total {_percent(total)}; each engine's share is scaled to fit.",
                style="yellow",
            ),
        ]
    first = next(iter(weights), "Ladder")
    parts += [
        Text(),
        Text.assemble(
            ("Change with  ", "dim"),
            f'awful consensus set "{first}=60"',
            ("  (others rebalance to 100%)", "dim"),
        ),
        Text.assemble(("Reset with   ", "dim"), "awful consensus reset"),
    ]
    return Group(*parts)


def _accuracy_cell(score: Score, best: float | None) -> Text:
    if score.accuracy is None:
        return Text("–", style="dim")
    text = f"{score.accuracy:.1%}"
    return Text(text, style="bold green" if best is not None and score.accuracy >= best else "")


def _fitted(console: Console, build: Callable[[bool], Table]) -> Table:
    """The table at its natural width if that fits the terminal, else its compact form."""
    table = build(False)
    unbounded = console.options.update_width(10_000)
    if Measurement.get(console, unbounded, table).maximum <= console.width:
        return table
    return build(True)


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
            Text("–" if name == CONSENSUS else _percent(weights.get(name, 0)), style="dim"),
            f"{score.tips:,}",
            f"{score.correct:,}",
            _accuracy_cell(score, best),
            error_cell,
        )
    return table


def _seasons_table(
    evaluation: Evaluation, best_of: Callable[[dict[str, Score]], float | None], compact: bool
) -> Table:
    """Accuracy per season and engine. Compact: fixed widths so headers wrap by word."""
    padding = (0, 0, 0, 1) if compact else (0, 1)
    table = Table(box=None, pad_edge=False, padding=padding, header_style="dim")
    table.add_column("Season", no_wrap=True)
    rows = []
    for year in evaluation.seasons:
        scores = evaluation.by_season[year]
        best = best_of(scores)
        rows.append(
            [Text(str(year), style="bold")] + [_accuracy_cell(scores[n], best) for n in scores]
        )
    for i, name in enumerate(evaluation.names, start=1):
        width = None
        if compact:  # the longest value or header word, so headers wrap between words
            longest_value = max((len(row[i]) for row in rows), default=0)
            width = max(longest_value, *(len(word) for word in name.split()))
        table.add_column(name, justify="right", width=width)
    for row in rows:
        table.add_row(*row)
    return table


def engines_view(
    evaluation: Evaluation, weights: dict[str, float], console: Console
) -> RenderableType:
    """Each engine's tipping record over stored seasons (SPEC R9)."""
    if not evaluation.seasons:
        return Group(
            Text("Engine results", style="bold"),
            Text(),
            Text("No completed games to score yet. Run awful update.", style="dim"),
        )
    first, last = evaluation.seasons[-1], evaluation.seasons[0]
    span = f"{first}–{last}" if first != last else str(first)
    games = evaluation.overall[CONSENSUS].games
    title = Text.assemble(
        ("Engine results", "bold"), ("  ·  ", "dim"), f"{games:,} home-and-away games, {span}"
    )

    def best_of(scores: dict[str, Score]) -> float | None:
        values = [s.accuracy for s in scores.values() if s.accuracy is not None]
        return max(values) if values else None

    summary = _fitted(
        console, lambda compact: _summary_table(evaluation, weights, best_of, compact)
    )
    seasons = _fitted(console, lambda compact: _seasons_table(evaluation, best_of, compact))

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
        Text("Accuracy by season", style="bold"),
        Text(),
        seasons,
        Text(),
        *(Text(note, style="dim") for note in notes),
    )
