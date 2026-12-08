# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Score prediction engines against past results (SPEC R9)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

from awful import db
from awful.engines import Engine, Prediction, consensus, consensus_weights, load_engines
from awful.engines.base import Matchup
from awful.squiggle import Game

CONSENSUS = "Consensus"


@dataclass
class Score:
    """How one engine (or the consensus) did over a set of games."""

    games: int = 0  # games it could have tipped
    tips: int = 0  # games it did tip (engines may abstain)
    correct: int = 0  # draws count as correct (standard tipping rules)
    margin_error: float = 0.0  # total absolute margin error, over tips with a margin
    margins: int = 0

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.tips if self.tips else None

    @property
    def mean_margin_error(self) -> float | None:
        return self.margin_error / self.margins if self.margins else None

    def add(self, game: Game, prediction: Prediction | None) -> None:
        self.games += 1
        if prediction is None:
            return
        self.tips += 1
        self.correct += bool(prediction.is_correct(game))
        if prediction.margin is not None:
            actual = game.hscore - game.ascore
            if prediction.winner_id != game.hteam_id:
                actual = -actual
            self.margin_error += abs(prediction.margin - actual)
            self.margins += 1


@dataclass
class Evaluation:
    """Scores per engine, overall and by season. Engine order: consensus, then engines."""

    names: list[str]
    seasons: list[int]
    overall: dict[str, Score] = field(default_factory=dict)
    by_season: dict[int, dict[str, Score]] = field(default_factory=dict)


def scored_games(conn: sqlite3.Connection) -> list[Game]:
    """Completed home-and-away games with known teams, oldest first."""
    return db.games_where(
        conn,
        "SELECT * FROM games WHERE complete = 100 AND is_final = 0"
        " AND hteam_id IS NOT NULL AND ateam_id IS NOT NULL ORDER BY start_unix, id",
    )


def evaluate(
    conn: sqlite3.Connection,
    engines: list[Engine] | None = None,
    weights: dict[str, float] | None = None,
    on_season: Callable[[int], None] | None = None,
) -> Evaluation:
    """Replay every engine over every stored completed home-and-away game.

    Engines only see results from before each game (they're given its kickoff time), so
    these are the tips they would have made at the time. The consensus uses `weights`
    (default: the current consensus weights).
    """
    engines = engines if engines is not None else load_engines(conn)
    weights = weights if weights is not None else consensus_weights(conn)
    names = [CONSENSUS, *(e.name for e in engines)]
    games = scored_games(conn)
    result = Evaluation(names, sorted({g.year for g in games}, reverse=True))
    result.overall = {n: Score() for n in names}

    season = None
    for game in games:
        if game.year != season:
            season = game.year
            result.by_season[season] = {n: Score() for n in names}
            if on_season:
                on_season(season)
        matchup = Matchup.from_game(game)
        tips = {e.name: e.predict(matchup) for e in engines}
        made = {name: p for name, p in tips.items() if p is not None}
        tips[CONSENSUS] = consensus(game.hteam_id, made, weights)
        for name in names:
            result.overall[name].add(game, tips[name])
            result.by_season[season][name].add(game, tips[name])
    return result
