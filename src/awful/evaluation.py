# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Score prediction engines against past results (SPEC R9)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

from awful import db
from awful.engines import (
    Consensus,
    Engine,
    Prediction,
    consensus,
    consensus_weights,
    load_engines,
)
from awful.engines.base import Matchup
from awful.squiggle import Game

CONSENSUS = "Consensus"
# The consensus with each season's weights tuned on earlier seasons only (SPEC R39).
WALK_FORWARD = "Walk-forward"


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
    """Scores per engine, overall and by season. Order: consensus, walk-forward (if asked
    for), then engines."""

    names: list[str]
    seasons: list[int]
    walk_forward_seasons: list[int] = field(default_factory=list)  # seasons it scored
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
    walk_forward: bool = False,
    on_step: Callable[[str], None] | None = None,
    weights_for: Callable[[Game], dict[str, float]] | None = None,
    on_consensus: Callable[[Game, Consensus | None], None] | None = None,
) -> Evaluation:
    """Replay every engine over every stored completed home-and-away game.

    Engines only see results from before each game (they're given its kickoff time), so
    these are the tips they would have made at the time. The consensus uses `weights`
    (default: the current consensus weights). With `walk_forward`, a WALK_FORWARD row
    scores the consensus with each season's weights tuned on earlier seasons only
    (SPEC R39); `on_step` hears about that tuning. With `weights_for`, each game's
    consensus uses the weights it gives for that game instead (as `awful results` does,
    with the weights in force when the game's round started, SPEC R44). `on_consensus`
    hears each game's consensus tip.
    """
    engines = engines if engines is not None else load_engines(conn)
    weights = weights if weights is not None else consensus_weights(conn)
    engine_names = [e.name for e in engines]
    names = [CONSENSUS, *([WALK_FORWARD] if walk_forward else []), *engine_names]
    games = scored_games(conn)
    result = Evaluation(names, sorted({g.year for g in games}, reverse=True))
    result.overall = {n: Score() for n in names}

    made_by_game: list[dict[str, Prediction]] = []
    season = None
    for game in games:
        if game.year != season:
            season = game.year
            result.by_season[season] = {n: Score() for n in names}
            if on_season:
                on_season(season)
        assert (
            game.hteam_id is not None and game.ateam_id is not None
        )  # scored games have both teams
        matchup = Matchup.from_game(game)
        tips = {e.name: e.predict(matchup) for e in engines}
        made = {name: p for name, p in tips.items() if p is not None}
        made_by_game.append(made)
        game_weights = weights_for(game) if weights_for else weights
        combined = consensus(game.hteam_id, made, game_weights)
        tips[CONSENSUS] = combined
        if on_consensus:
            on_consensus(game, combined)
        for name in (CONSENSUS, *engine_names):
            result.overall[name].add(game, tips[name])
            result.by_season[game.year][name].add(game, tips[name])

    if walk_forward:
        _walk_forward(result, engine_names, games, made_by_game, weights, on_step)
    return result


def _walk_forward(
    result: Evaluation,
    engine_names: list[str],
    games: list[Game],
    made_by_game: list[dict[str, Prediction]],
    weights: dict[str, float],
    on_step: Callable[[str], None] | None,
) -> None:
    """Fill in the WALK_FORWARD scores from tips already made (SPEC R39).

    Engines with no consensus weight are left out, so an engine kept out of the
    consensus (such as a new one on trial) doesn't change the line.
    """
    from awful.retune import build_cache
    from awful.walkforward import tune_by_season

    names = [n for n in engine_names if weights.get(n, 0.0) > 0] or engine_names
    made_by_game = [{n: tip for n, tip in made.items() if n in names} for made in made_by_game]
    tuned = tune_by_season(build_cache(names, games, made_by_game), on_step=on_step)
    result.walk_forward_seasons = sorted(tuned, reverse=True)
    for game, made in zip(games, made_by_game, strict=True):
        assert game.hteam_id is not None  # scored games have both teams
        season_weights = tuned.get(game.year)
        tip = consensus(game.hteam_id, made, season_weights) if season_weights else None
        result.overall[WALK_FORWARD].add(game, tip)
        result.by_season[game.year][WALK_FORWARD].add(game, tip)
