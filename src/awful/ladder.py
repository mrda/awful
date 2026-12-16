# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Premiership ladder (SPEC R8)."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, replace

from awful import db

WIN_POINTS = 4
DRAW_POINTS = 2


@dataclass(frozen=True, slots=True)
class LadderEntry:
    position: int
    team_id: int
    team: str
    played: int
    wins: int
    losses: int
    draws: int
    points_for: int
    points_against: int
    predicted_margin: float = 0.0  # net margin of games counted as tipped; breaks ties

    @property
    def points(self) -> int:
        return self.wins * WIN_POINTS + self.draws * DRAW_POINTS

    @property
    def percentage(self) -> float:
        """Points for as a percentage of points against."""
        if self.points_against == 0:
            return math.inf if self.points_for else 0.0
        return 100 * self.points_for / self.points_against


def ladder(
    conn: sqlite3.Connection,
    year: int,
    through_round: int | None = None,
    predicted: Mapping[int, tuple[int, float | None]] | None = None,
) -> list[LadderEntry]:
    """The home-and-away ladder for `year` after `through_round` (default: latest results).

    Every team with a home-and-away fixture that season appears, even before playing.
    Order: premiership points, then percentage, then team name.

    `predicted` (game id -> (winning team id, margin)) counts games not yet played as the
    consensus tips them (R36). They carry no scores, so percentage comes from played games
    only; between teams still level, the larger net predicted margin goes first.
    """
    predicted = predicted or {}
    names = {t.id: t.name for t in db.teams(conn)}
    tally: dict[int, dict[str, int]] = {}
    margins: dict[int, float] = {}  # net predicted margin, for teams level on points

    def row(team_id: int) -> dict[str, int]:
        return tally.setdefault(
            team_id, dict(wins=0, losses=0, draws=0, points_for=0, points_against=0)
        )

    for game in db.season_games(conn, year):
        if game.is_final or game.hteam_id is None or game.ateam_id is None:
            continue
        home, away = row(game.hteam_id), row(game.ateam_id)
        if through_round is not None and game.round > through_round:
            continue
        if not game.is_complete:
            if game.id in predicted:
                winner, margin = predicted[game.id]
                loser = game.ateam_id if winner == game.hteam_id else game.hteam_id
                row(winner)["wins"] += 1
                row(loser)["losses"] += 1
                margins[winner] = margins.get(winner, 0.0) + (margin or 0.0)
                margins[loser] = margins.get(loser, 0.0) - (margin or 0.0)
            continue
        for side, scored, conceded in (
            (home, game.hscore, game.ascore),
            (away, game.ascore, game.hscore),
        ):
            outcome = "wins" if scored > conceded else "losses" if scored < conceded else "draws"
            side[outcome] += 1
            side["points_for"] += scored
            side["points_against"] += conceded

    entries = [
        LadderEntry(
            position=0,
            team_id=team_id,
            team=names.get(team_id, f"Team {team_id}"),
            played=t["wins"] + t["losses"] + t["draws"],
            predicted_margin=margins.get(team_id, 0.0),
            **t,
        )
        for team_id, t in tally.items()
    ]
    entries.sort(key=lambda e: (-e.points, -e.percentage, -e.predicted_margin, e.team))
    return [replace(e, position=i) for i, e in enumerate(entries, start=1)]
