# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Pluggable prediction framework (SPEC R4, R17)."""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import ClassVar

from awful import db
from awful.squiggle import Game


@dataclass(frozen=True, slots=True)
class Matchup:
    """The question every engine answers: these two teams, at this ground, who wins?

    `year`, `round` and `start` say *when* the game is, so engines only use information
    available before it (important when replaying history, SPEC R9).
    """

    year: int
    round: int
    home_id: int
    away_id: int
    venue: str
    start: datetime
    game_id: int | None = None  # the stored game, if it is one

    @classmethod
    def from_game(cls, game: Game) -> Matchup:
        if game.hteam_id is None or game.ateam_id is None:
            raise ValueError(f"game {game.id} has no teams yet")
        return cls(
            game.year,
            game.round,
            game.hteam_id,
            game.ateam_id,
            game.venue,
            game.start,
            game.id,
        )


@dataclass(frozen=True, slots=True)
class Prediction:
    """An engine's tip. Engines always pick a winner; they never tip a draw."""

    winner_id: int
    confidence: float | None = None  # probability the tip is right, 0.5-1.0
    margin: float | None = None  # predicted winning margin, in points
    note: str | None = None  # a short note shown beside the engine's name, e.g. its odds

    def is_correct(self, game: Game) -> bool | None:
        """Whether the tip was right; draws count as correct. None if not yet played."""
        if not game.is_complete:
            return None
        return game.is_draw or game.winner_id == self.winner_id


@dataclass(frozen=True, slots=True)
class Consensus(Prediction):
    """The engines' combined view of a game (SPEC R18)."""

    support: float = 0.0  # share of the total weight behind the winner, 0-1
    engines: int = 0  # engines that made a prediction


def consensus(
    home_id: int,
    predictions: Mapping[str, Prediction],
    weights: Mapping[str, float] | None = None,
) -> Consensus | None:
    """Combine engine predictions into a weighted-majority tip (SPEC R18).

    Each engine's vote counts in proportion to its weight (engine name -> weight; equal
    weights if None, and engines missing from `weights` count for nothing). A tied vote
    goes to the side whose backers predict the larger average margin, then to the home
    team. The margin comes from every engine's margin, not just the winner's backers
    (see _consensus_margin), but never changes the tip.
    Returns None if there are no predictions.
    """
    if not predictions:
        return None
    weight = {name: 1.0 if weights is None else weights.get(name, 0.0) for name in predictions}
    if not any(weight.values()):  # nothing carries weight: fall back to equal votes
        weight = dict.fromkeys(predictions, 1.0)
        weights = None  # and the margin is averaged over those votes too

    votes: dict[int, float] = {}
    margin_sums: dict[int, list[float]] = {}  # team -> [weighted margin sum, weight sum]
    for name, p in predictions.items():
        votes[p.winner_id] = votes.get(p.winner_id, 0.0) + weight[name]
        if p.margin is not None and weight[name] > 0:
            sums = margin_sums.setdefault(p.winner_id, [0.0, 0.0])
            sums[0] += p.margin * weight[name]
            sums[1] += weight[name]

    def average_margin(team_id: int) -> float | None:
        sums = margin_sums.get(team_id)
        return sums[0] / sums[1] if sums else None

    def rank(team_id: int) -> tuple[float, float, bool]:
        return (round(votes[team_id], 9), average_margin(team_id) or 0.0, team_id == home_id)

    winner = max(votes, key=rank)
    return Consensus(
        winner_id=winner,
        margin=_consensus_margin(home_id, winner, predictions, weight, weights),
        support=votes[winner] / sum(votes.values()),
        engines=len(predictions),
    )


# The consensus margin (SPEC R18): the weighted average of every engine's margin from the
# home team's point of view (abstaining engines count as 0), times MARGIN_SCALE, plus
# HOME_ADJUSTMENT. Both were fitted to 2017-2026 results with the default weights; they
# cut the average margin error from 26.8 to 26.4 points in leave-one-season-out tests.
MARGIN_SCALE = 1.87
HOME_ADJUSTMENT = -1.3
# When that margin favours the other team, the vote still decides the tip, by this much.
CLOSE_MARGIN = 1.0


# How the consensus works, for `awful engines explain`.
CONSENSUS_EXPLANATION: tuple[tuple[str, str], ...] = (
    (
        "Tips",
        "A weighted vote: each engine backs a team with its share of the consensus "
        "(see awful consensus), and the team with more weight behind it is tipped. The "
        "percentage shown is that share. Engines that abstain don't vote.",
    ),
    (
        "Margin",
        f"Every engine's margin from the home team's side (0 for engines without one), "
        f"averaged by weight and × {MARGIN_SCALE:g}, with {abs(HOME_ADJUSTMENT):g} points "
        f"{'taken off' if HOME_ADJUSTMENT < 0 else 'added to'} the home team's side. If "
        f"that leans the other way, the vote still stands, by {CLOSE_MARGIN:g} point.",
    ),
    (
        "Ties",
        "An evenly split vote goes to the side whose backers predict the bigger margin, "
        "then to the home team.",
    ),
)


def _consensus_margin(
    home_id: int,
    winner: int,
    predictions: Mapping[str, Prediction],
    weight: Mapping[str, float],
    weights: Mapping[str, float] | None,
) -> float | None:
    if all(p.margin is None for p in predictions.values()):
        return None
    total = sum(weights.values()) if weights and any(weights.values()) else sum(weight.values())
    signed = sum(
        weight[name] * p.margin * (1 if p.winner_id == home_id else -1)
        for name, p in predictions.items()
        if p.margin is not None
    )
    home_margin = HOME_ADJUSTMENT + MARGIN_SCALE * signed / total
    winner_margin = home_margin if winner == home_id else -home_margin
    return max(CLOSE_MARGIN, winner_margin)


class Engine(ABC):
    """Base class for prediction engines. Subclasses set `name` and implement `predict`.

    One instance is used per command, so engines may cache within an instance.
    """

    name: ClassVar[str]
    description: ClassVar[str]
    # A detailed explanation for `awful engines explain`: (heading, text) pairs.
    explanation: ClassVar[tuple[tuple[str, str], ...]] = ()
    # Default share of the consensus, as a percentage (SPEC R20). Users can override it
    # with `awful consensus set`.
    default_weight: ClassVar[float] = 0.0

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    @classmethod
    def available(cls, conn: sqlite3.Connection) -> bool:
        """Whether the engine can tip anything with this database. Engines that can't
        (Tipping Odds without odds) are left out everywhere: tips, the consensus,
        weights and explanations."""
        return True

    @abstractmethod
    def predict(self, matchup: Matchup) -> Prediction | None:
        """The engine's tip, or None to abstain (favour neither team)."""


_REGISTRY: dict[str, type[Engine]] = {}


def register[E: Engine](cls: type[E]) -> type[E]:
    """Class decorator adding an engine to the registry. Names must be unique (R17)."""
    name = getattr(cls, "name", "").strip()
    if not name:
        raise ValueError(f"{cls.__name__} must define a name")
    if name.casefold() in (n.casefold() for n in _REGISTRY):
        raise ValueError(f"an engine named {name!r} is already registered")
    _REGISTRY[name] = cls
    return cls


def engine_classes(conn: sqlite3.Connection | None = None) -> list[type[Engine]]:
    """Registered engines, in registration order; with `conn`, only those available
    with that database (see Engine.available)."""
    classes = list(_REGISTRY.values())
    return classes if conn is None else [c for c in classes if c.available(conn)]


def load_engines(conn: sqlite3.Connection) -> list[Engine]:
    """An instance of every engine available with this database."""
    return [cls(conn) for cls in engine_classes(conn)]


def consensus_weights(conn: sqlite3.Connection, at: datetime | None = None) -> dict[str, float]:
    """Each registered engine's consensus weight (percent): the user's, else the default.

    With `at`, the weights that were in force then (SPEC R40): the last recorded change
    at or before `at`, or the oldest recorded weights if `at` is earlier than every
    change. An engine missing from that record (added since) counts for nothing, so a
    past round keeps the weights it was shown with. A moment after the latest change,
    no recorded changes, or no `at`: the current weights (the user's, else the defaults).
    """
    current = db.engine_weights(conn)
    if at is not None:
        snapshots = db.weight_snapshots(conn)
        moment = at.timestamp()
        if snapshots and moment < snapshots[-1][0]:
            earlier = [weights for unix, weights in snapshots if unix <= moment]
            recorded = earlier[-1] if earlier else snapshots[0][1]
            return {cls.name: recorded.get(cls.name, 0.0) for cls in engine_classes(conn)}
    return {cls.name: current.get(cls.name, cls.default_weight) for cls in engine_classes(conn)}


def change_weights(
    conn: sqlite3.Connection, weights: Mapping[str, float] | None, now: datetime | None = None
) -> None:
    """Save new consensus weights (None restores the defaults) and record the change.

    The first recorded change also records the weights it replaces, as in force since
    the beginning, so rounds before it keep the weights they were shown with.
    """
    now = now or datetime.now(UTC)
    snapshots = []
    if not db.weight_snapshots(conn):
        snapshots.append((datetime.fromtimestamp(0, UTC), consensus_weights(conn)))
    defaults = {cls.name: cls.default_weight for cls in engine_classes(conn)}
    snapshots.append((now, defaults if weights is None else defaults | dict(weights)))
    db.save_weight_change(conn, None if weights is None else dict(weights), snapshots)


def round_start(games: list[Game]) -> datetime | None:
    """When a round's first game starts: the moment its weights are taken from (R40)."""
    return min((g.start for g in games), default=None)


def find_engine(name: str, conn: sqlite3.Connection | None = None) -> type[Engine] | None:
    """Look up a registered engine by name, ignoring case (with `conn`, only among the
    engines available with that database)."""
    return next((c for c in engine_classes(conn) if c.name.casefold() == name.casefold()), None)


def predict_games(engines: list[Engine], games: list[Game]) -> dict[int, dict[str, Prediction]]:
    """Each engine's tip for each game with known teams: {game id: {engine name: tip}}.

    Engines that abstain on a game are left out of that game's tips.
    """
    tips: dict[int, dict[str, Prediction]] = {}
    for game in games:
        if game.hteam_id is None or game.ateam_id is None:
            continue
        matchup = Matchup.from_game(game)
        predictions = ((engine.name, engine.predict(matchup)) for engine in engines)
        tips[game.id] = {name: p for name, p in predictions if p is not None}
    return tips
