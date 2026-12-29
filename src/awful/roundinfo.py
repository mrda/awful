# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The data behind a round: what each game says, with no presentation.

render.py turns these records into terminal output; other front ends can use them directly.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from awful.engines import Prediction, consensus
from awful.rounds import Round, dates_unconfirmed
from awful.squiggle import Game, Team
from awful.venues import zone

# Shorter display names where the official one is unwieldy in a table.
DISPLAY_NAMES = {"Greater Western Sydney": "GWS Giants"}


def after_label(round_name: str) -> str:
    """ "after Round 6", "after the Opening Round"."""
    return f"after {round_name}" if round_name.startswith("Round") else f"after the {round_name}"


def games_still_to_play(games: list[Game]) -> str:
    left = sum(not g.is_complete for g in games)
    return f" · {left} game{'s' if left != 1 else ''} still to play" if left else ""


def tipped_label(tipped: int) -> str:
    """For a predicted ladder: " · 18 games tipped by awful"."""
    return f" · {tipped} game{'s' if tipped != 1 else ''} tipped by awful"


def display_name(name: str) -> str:
    return DISPLAY_NAMES.get(name, name)


def local_start(game: Game) -> datetime:
    """The game's start time in its ground's local time zone."""
    return game.start.astimezone(zone(game.venue))


def day_label(game: Game) -> str:
    """e.g. "Fri 23 Apr"."""
    return local_start(game).strftime("%a %-d %b")


def time_parts(game: Game) -> tuple[str, str]:
    """The start time and time zone name, e.g. ("7:30pm", "AEDT")."""
    local = local_start(game)
    time = local.strftime("%-I:%M%p" if local.minute else "%-I%p").lower()
    return time, local.tzname() or ""


def time_label(game: Game) -> str:
    """e.g. "7:30pm AEDT" or "2pm AEST"."""
    return " ".join(time_parts(game))


def status(game: Game) -> str:
    """ "live" while in progress, "played" once complete, otherwise "upcoming"."""
    if 0 < game.complete < 100:
        return "live"
    return "played" if game.is_complete else "upcoming"


@dataclass(frozen=True)
class TeamInfo:
    id: int
    name: str
    abbrev: str


@dataclass(frozen=True)
class Tip:
    """A tip for a game. `winner` is None only if the team is unknown.

    `correct` is None until the game is played. `share` is the consensus's share of the
    engine weight (0-1), set only for the consensus and only with more than one engine.
    """

    winner: TeamInfo | None
    margin: float | None
    correct: bool | None
    share: float | None = None


@dataclass(frozen=True)
class EngineLine:
    """One engine's view of a game. `tip` is None when the engine abstained."""

    name: str
    weight: float
    tip: Tip | None
    note: str | None = None  # shown beside the name, e.g. Tipping Odds' prices


@dataclass(frozen=True)
class GameInfo:
    game: Game
    status: str  # "live", "played" or "upcoming"
    day: str
    time: str
    home: TeamInfo | None
    away: TeamInfo | None
    winner: TeamInfo | None
    margin: int
    is_draw: bool
    consensus: Tip | None
    consensus_support: float | None
    engines: list[EngineLine]  # [] when the game has no predictions
    confirmed: bool = True  # False while the start is only a placeholder


@dataclass(frozen=True)
class TallyEntry:
    """How often the consensus or an engine was right in the round's played games."""

    name: str
    correct: int
    tipped: int
    best: bool  # the highest accuracy in the round


@dataclass(frozen=True)
class SeasonScore:
    """How often the consensus was right in a season's home-and-away games so far (R35)."""

    correct: int
    tipped: int
    so_far: bool  # the season has home-and-away games after this round, or still to play


@dataclass(frozen=True)
class RoundInfo:
    year: int
    number: int
    name: str
    games: list[GameInfo]
    engine_names: list[str]  # heaviest weight first when weights are given
    weights: dict[str, float] | None
    tally: list[TallyEntry]  # [] when there are no engines or no played games
    span: str  # the dates the round covers, e.g. "Fri 23 – Sun 25 Apr"
    played: int
    total: int
    off_season: bool
    resting: list[TeamInfo] = field(default_factory=list)  # in the season, not in this round


def round_info(
    rnd: Round,
    teams: dict[int, Team],
    predictions: dict[int, dict[str, Prediction]] | None,
    engine_names: list[str] | None,
    weights: dict[str, float] | None,
    season_games: list[Game] | None = None,
) -> RoundInfo:
    """Everything a round's view needs: game results, consensus, engine tips and tallies.

    `season_games` (the whole season's games) lets the view name the teams that have no
    game this round; without it `resting` is empty."""
    predictions = predictions or {}
    names = list(engine_names or [])
    if weights is not None and names:
        names = sorted(names, key=lambda name: -weights.get(name, 0.0))
    confirmed = not dates_unconfirmed(rnd.games)
    games = [
        _game_info(game, predictions.get(game.id, {}), names, weights, teams, confirmed=confirmed)
        for game in rnd.games
    ]
    return RoundInfo(
        year=rnd.year,
        number=rnd.number,
        name=rnd.name,
        games=games,
        engine_names=names,
        weights=weights,
        tally=_tally(games, names),
        span=_span(rnd.games) if confirmed else "dates to be confirmed",
        played=sum(g.is_complete for g in rnd.games),
        total=len(rnd.games),
        off_season=rnd.off_season,
        resting=_resting(rnd, season_games, teams),
    )


def _resting(rnd: Round, season_games: list[Game] | None, teams: dict[int, Team]) -> list[TeamInfo]:
    """Teams with a home-and-away game in the season but none in this round, by name.

    Only teams that have fixtures this season count, so a club joining later (Tasmania)
    appears once it has games. Finals rounds have no resting teams."""
    if not season_games or any(g.is_final for g in rnd.games):
        return []
    season = {
        team_id
        for g in season_games
        if not g.is_final
        for team_id in (g.hteam_id, g.ateam_id)
        if team_id is not None
    }
    in_round = {
        team_id for g in rnd.games for team_id in (g.hteam_id, g.ateam_id) if team_id is not None
    }
    resting = [_team_info(teams, team_id) for team_id in season - in_round if team_id in teams]
    return sorted((t for t in resting if t is not None), key=lambda t: t.name)


def _team_info(teams: dict[int, Team], team_id: int | None) -> TeamInfo | None:
    team = teams.get(team_id) if team_id is not None else None
    return None if team is None else TeamInfo(team.id, team.name, team.abbrev)


def _tip(game: Game, prediction: Prediction, teams: dict[int, Team], share=None) -> Tip:
    return Tip(
        winner=_team_info(teams, prediction.winner_id),
        margin=prediction.margin,
        correct=prediction.is_correct(game),
        share=share,
    )


def _game_info(
    game: Game,
    tips: dict[str, Prediction],
    names: list[str],
    weights: dict[str, float] | None,
    teams: dict[int, Team],
    *,
    confirmed: bool = True,
) -> GameInfo:
    combined = consensus(game.hteam_id, tips, weights) if game.hteam_id is not None else None
    support = combined.support if combined is not None and combined.engines > 1 else None
    consensus_tip = None if combined is None else _tip(game, combined, teams, share=support)
    engines = []
    if tips:
        for name in names:
            prediction = tips.get(name)
            tip = None if prediction is None else _tip(game, prediction, teams)
            note = None if prediction is None else prediction.note
            engines.append(EngineLine(name, _weight(name, weights), tip, note))
    return GameInfo(
        game=game,
        status=status(game),
        day=day_label(game) if confirmed else "Date to be confirmed",
        time=time_label(game) if confirmed else "TBC",
        home=_team_info(teams, game.hteam_id),
        away=_team_info(teams, game.ateam_id),
        winner=_team_info(teams, game.winner_id),
        margin=abs(game.hscore - game.ascore),
        is_draw=game.is_draw,
        consensus=consensus_tip,
        consensus_support=support,
        engines=engines,
        confirmed=confirmed,
    )


def season_games_to(season_games: list[Game], number: int) -> list[Game]:
    """The season's played home-and-away games up to and including round `number`."""
    return [g for g in season_games if not g.is_final and g.round <= number and g.is_complete]


def season_score(
    season_games: list[Game],
    number: int,
    teams: dict[int, Team],
    predictions: dict[int, dict[str, Prediction]],
    engine_names: list[str],
    weights: dict[str, float] | None,
    round_weights: Callable[[int], dict[str, float] | None] | None = None,
) -> SeasonScore | None:
    """The consensus's running tally for the season, through round `number` (R35).

    Counts played home-and-away games only, as the round tally does (draws count as
    right); None until the consensus has tipped a played game this season. Each game
    uses `round_weights(its round)` when given (and not None), else `weights`.
    """
    names = sorted(engine_names, key=lambda name: -(weights or {}).get(name, 0.0))
    correct = tipped = 0
    for game in season_games_to(season_games, number):
        own = round_weights(game.round) if round_weights else None
        tip = _game_info(
            game, predictions.get(game.id, {}), names, weights if own is None else own, teams
        ).consensus
        if tip is not None:
            correct += bool(tip.correct)
            tipped += 1
    if not tipped:
        return None
    so_far = any(not g.is_final and (g.round > number or not g.is_complete) for g in season_games)
    return SeasonScore(correct, tipped, so_far)


def _weight(name: str, weights: dict[str, float] | None) -> float:
    """An engine's consensus weight; equal votes (1.0) when the round has no weights."""
    return 1.0 if weights is None else weights.get(name, 0.0)


def _tally(games: list[GameInfo], names: list[str]) -> list[TallyEntry]:
    """Correct and tipped counts for the consensus and each engine over played games."""
    if not names:
        return []
    # name -> [correct, tipped], in display order even if an engine's first tip is late
    counts: dict[str, list[int]] = {name: [0, 0] for name in ("Consensus", *names)}
    for info in games:
        if info.status != "played" or not info.engines:
            continue
        tips = [("Consensus", info.consensus)] + [(line.name, line.tip) for line in info.engines]
        for name, tip in tips:
            if tip is not None:
                counts[name][0] += bool(tip.correct)
                counts[name][1] += 1
    counts = {name: count for name, count in counts.items() if count[1]}
    if not counts:
        return []
    best = max(correct / tipped for correct, tipped in counts.values())
    return [
        TallyEntry(name, correct, tipped, correct / tipped >= best)
        for name, (correct, tipped) in counts.items()
    ]


def _span(games: list[Game]) -> str:
    """e.g. "Fri 23 – Sun 25 Apr", "Fri 23 Apr – Sun 2 May" across months, or "Fri 23 Apr"."""
    if not games:
        return ""
    first, last = local_start(games[0]), local_start(games[-1])
    if first.date() == last.date():
        return f"{first:%a %-d %b}"
    if first.month == last.month:
        return f"{first:%a %-d} – {last:%a %-d %b}"
    return f"{first:%a %-d %b} – {last:%a %-d %b}"
