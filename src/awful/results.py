# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""awful's tipping record, season by season (SPEC R44).

For every stored season, how many played home-and-away games the consensus tipped
correctly. Each round uses the consensus weights in force when it started (R40), and the
engines only see results from before each game, so these are the tips awful would have
shown at the time. The scoring is shared with `awful engines` (evaluation.evaluate).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from awful import db
from awful.engines import Engine, consensus_weights
from awful.evaluation import CONSENSUS, evaluate
from awful.squiggle import Game


@dataclass(frozen=True)
class SeasonResult:
    year: int
    correct: int  # draws count as correct (standard tipping rules)
    games: int  # played home-and-away games the consensus tipped
    in_progress: bool  # the season still has home-and-away games to play

    @property
    def percentage(self) -> float:
        return 100 * self.correct / self.games if self.games else 0.0


def round_weights(conn: sqlite3.Connection, season: list[Game]) -> dict[int, dict[str, float]]:
    """Each home-and-away round's consensus weights: those in force when it started (R40)."""
    starts: dict[int, datetime] = {}
    for game in season:
        if not game.is_final:
            starts[game.round] = min(starts.get(game.round, game.start), game.start)
    return {number: consensus_weights(conn, at=start) for number, start in starts.items()}


def season_results(
    conn: sqlite3.Connection, engines: list[Engine] | None = None
) -> list[SeasonResult]:
    """awful's record in each stored season with a tipped, played game, newest first.

    Scored by the same replay as `awful engines` (evaluation.evaluate), with each round's
    consensus using the weights in force when that round started.
    """
    seasons: dict[int, list[Game]] = {}
    by_round: dict[int, dict[int, dict[str, float]]] = {}

    def season(year: int) -> list[Game]:
        if year not in seasons:
            seasons[year] = db.season_games(conn, year)
        return seasons[year]

    def weights_for(game: Game) -> dict[str, float]:
        if game.year not in by_round:
            by_round[game.year] = round_weights(conn, season(game.year))
        return by_round[game.year][game.round]

    evaluation = evaluate(conn, engines, weights_for=weights_for)
    results = []
    for year in evaluation.seasons:  # newest first
        score = evaluation.by_season[year][CONSENSUS]
        if not score.tips:
            continue
        in_progress = any(not g.is_final and not g.is_complete for g in season(year))
        results.append(SeasonResult(year, score.correct, score.tips, in_progress))
    return results


def total(results: list[SeasonResult]) -> SeasonResult | None:
    """All seasons together; None with no seasons."""
    if not results:
        return None
    correct = sum(r.correct for r in results)
    games = sum(r.games for r in results)
    return SeasonResult(0, correct, games, any(r.in_progress for r in results))
