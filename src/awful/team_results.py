# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""One team's home-and-away season, round by round (SPEC R51).

Shared by `awful team` and the web page's Team Results pop-up, so the two always agree.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from awful import db
from awful.engines import Engine, Prediction, load_engines, predict_games
from awful.engines.base import consensus
from awful.predicted import ladder_after
from awful.results import round_weights
from awful.squiggle import Game, Team


@dataclass(frozen=True)
class TeamRound:
    """One round of a team's season: its game (None for a bye), the consensus tip for it,
    and the team's ladder position after the round."""

    number: int
    name: str
    position: int | None
    predicted: bool  # the position counts games still to play as awful tips them
    game: Game | None
    tip: Prediction | None

    @property
    def status(self) -> str | None:
        """ "played", "live" or "upcoming"; None for a bye."""
        if self.game is None:
            return None
        if self.game.is_complete:
            return "played"
        return "live" if self.game.complete else "upcoming"

    @property
    def correct(self) -> bool | None:
        """Whether the tip was right (draws count as right); None until played."""
        if self.game is None or self.tip is None or not self.game.is_complete:
            return None
        return self.game.is_draw or self.tip.winner_id == self.game.winner_id


@dataclass(frozen=True)
class TeamSeasons:
    year: int
    teams: list[Team]  # the teams that played, by name
    rounds: dict[int, list[TeamRound]]  # team id -> its rounds, in order


def team_results(
    conn: sqlite3.Connection,
    year: int,
    engines: list[Engine] | None = None,
    predictions: dict[int, dict[str, Prediction]] | None = None,
) -> TeamSeasons:
    """Every team's home-and-away rounds in `year`.

    Each round's tip uses the weights in force when it started (R40). A position is
    predicted, as the Ladder's is (R36), until every game of its round is played.
    `predictions` (game id -> engine name -> Prediction) saves predicting games again.
    """
    season = [g for g in db.season_games(conn, year) if not g.is_final]
    if engines is None:
        engines = load_engines(conn)
    if predictions is None:
        predictions = predict_games(engines, season)
    by_id = {t.id: t for t in db.teams(conn)}
    weights = round_weights(conn, season)
    numbers = sorted({g.round for g in season})
    by_round = {n: [g for g in season if g.round == n] for n in numbers}
    positions: dict[int, tuple[dict[int, int], bool]] = {}
    for n in numbers:
        after = ladder_after(conn, year, n, by_round[n], engines, predictions)
        positions[n] = ({e.team_id: e.position for e in after.entries}, after.predicted)

    playing = sorted(
        {t for g in season for t in (g.hteam_id, g.ateam_id) if t is not None and t in by_id},
        key=lambda t: by_id[t].name,
    )
    rounds: dict[int, list[TeamRound]] = {}
    for team_id in playing:
        rows = []
        for n in numbers:
            at, predicted = positions[n]
            name = by_round[n][0].roundname
            games = [g for g in by_round[n] if team_id in (g.hteam_id, g.ateam_id)]
            if not games:
                rows.append(TeamRound(n, name, at.get(team_id), predicted, None, None))
            for g in games:
                tip = None
                if g.hteam_id is not None and g.ateam_id is not None:
                    tip = consensus(g.hteam_id, predictions.get(g.id, {}), weights[g.round])
                rows.append(TeamRound(n, name, at.get(team_id), predicted, g, tip))
        rounds[team_id] = rows
    return TeamSeasons(year, [by_id[t] for t in playing], rounds)
