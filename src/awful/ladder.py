# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Premiership ladder (SPEC R8)."""

from __future__ import annotations

import math
import sqlite3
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
    conn: sqlite3.Connection, year: int, through_round: int | None = None
) -> list[LadderEntry]:
    """The home-and-away ladder for `year` after `through_round` (default: latest results).

    Every team with a home-and-away fixture that season appears, even before playing.
    Order: premiership points, then percentage, then team name.
    """
    names = {t.id: t.name for t in db.teams(conn)}
    tally: dict[int, dict[str, int]] = {}

    def row(team_id: int) -> dict[str, int]:
        return tally.setdefault(
            team_id, dict(wins=0, losses=0, draws=0, points_for=0, points_against=0)
        )

    for game in db.season_games(conn, year):
        if game.is_final or game.hteam_id is None or game.ateam_id is None:
            continue
        home, away = row(game.hteam_id), row(game.ateam_id)
        if not game.is_complete or (through_round is not None and game.round > through_round):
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
            **t,
        )
        for team_id, t in tally.items()
    ]
    entries.sort(key=lambda e: (-e.points, -e.percentage, e.team))
    return [replace(e, position=i) for i, e in enumerate(entries, start=1)]
