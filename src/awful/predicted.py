# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The ladder after a round, predicted where games are still to play (SPEC R25, R36).

Shared by `awful ladder` and the web page's Ladder pop-up, so the two always agree.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from awful import db
from awful.engines import Engine, Prediction, consensus, load_engines, predict_games
from awful.ladder import LadderEntry, ladder
from awful.results import round_weights
from awful.squiggle import Game


@dataclass(frozen=True, slots=True)
class LadderAfter:
    entries: list[LadderEntry]
    predicted: bool  # games up to this round still to play count as the consensus tips
    tipped: int  # how many games awful tipped to get there


def consensus_tips(
    conn: sqlite3.Connection,
    games: list[Game],
    engines: list[Engine] | None,
    predictions: dict[int, dict[str, Prediction]] | None,
    weights: dict[int, dict[str, float]],
) -> dict[int, tuple[int, float | None]]:
    """The consensus's tip for each of `games`: game id -> (winning team id, margin), each
    with `weights[its round]`."""
    known = predictions or {}
    needed = [g for g in games if g.id not in known]
    if needed:
        known = {**known, **predict_games(engines or load_engines(conn), needed)}
    winners = {}
    for game in games:
        if game.hteam_id is None or game.ateam_id is None:
            continue  # a final whose teams aren't known yet
        tip = consensus(game.hteam_id, known.get(game.id, {}), weights[game.round])
        if tip is not None:
            winners[game.id] = (tip.winner_id, tip.margin)
    return winners


def ladder_after(
    conn: sqlite3.Connection,
    year: int,
    number: int,
    round_games: list[Game],
    engines: list[Engine] | None = None,
    predictions: dict[int, dict[str, Prediction]] | None = None,
) -> LadderAfter:
    """The ladder after round `number`, whose games are `round_games`.

    Once every game of the round is played it is the table as it stood then. Before that
    it is predicted: games still to play up to and including this round count as the
    consensus tips them, each with the weights in force when its round started (R40).
    `predictions` (game id -> engine name -> Prediction) saves predicting games again.
    """
    if all(g.is_complete for g in round_games):
        return LadderAfter(ladder(conn, year, number), predicted=False, tipped=0)
    season = db.season_games(conn, year)
    to_play = [g for g in season if not g.is_final and g.round <= number and not g.is_complete]
    tips = consensus_tips(conn, to_play, engines, predictions, round_weights(conn, season))
    return LadderAfter(ladder(conn, year, number, predicted=tips), predicted=True, tipped=len(tips))
