# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Queries over the local database that are useful for tipping (SPEC R3).

Cross-season queries take an optional `before` cutoff so prediction engines can be
replayed over past games without seeing results they shouldn't know about (SPEC R9).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from awful import db
from awful.ladder import ladder
from awful.squiggle import Game
from awful.venues import canonical


@dataclass(frozen=True, slots=True)
class Record:
    wins: int = 0
    losses: int = 0
    draws: int = 0

    @property
    def played(self) -> int:
        return self.wins + self.losses + self.draws

    @property
    def win_rate(self) -> float | None:
        """Share of games won, counting draws as half a win; None if no games."""
        return (self.wins + self.draws / 2) / self.played if self.played else None


@dataclass(frozen=True, slots=True)
class Streak:
    result: Literal["W", "L", "D"]
    length: int


def _result_for(game: Game, team_id: int) -> Literal["W", "L", "D"]:
    if game.is_draw:
        return "D"
    return "W" if game.winner_id == team_id else "L"


def _record(games: list[Game], team_id: int) -> Record:
    results = [_result_for(g, team_id) for g in games]
    return Record(results.count("W"), results.count("L"), results.count("D"))


def _completed_games(
    conn: sqlite3.Connection, where: str, params: tuple, before: datetime | None
) -> list[Game]:
    sql = f"SELECT * FROM games WHERE complete = 100 AND ({where})"
    if before is not None:
        sql += " AND start_unix < ?"
        params = (*params, int(before.timestamp()))
    return db.games_where(conn, sql + " ORDER BY start_unix, id", params)


def ladder_positions(
    conn: sqlite3.Connection, year: int, *team_ids: int, through_round: int | None = None
) -> dict[int, int | None]:
    """Ladder position of each team (None if not in that season's ladder)."""
    positions = {e.team_id: e.position for e in ladder(conn, year, through_round)}
    return {t: positions.get(t) for t in team_ids}


def head_to_head_games(
    conn: sqlite3.Connection, team_id: int, opponent_id: int, *, before: datetime | None = None
) -> list[Game]:
    """Completed games between the two teams, oldest first, finals included."""
    return _completed_games(
        conn,
        "(hteam_id = ? AND ateam_id = ?) OR (hteam_id = ? AND ateam_id = ?)",
        (team_id, opponent_id, opponent_id, team_id),
        before,
    )


def head_to_head(
    conn: sqlite3.Connection, team_id: int, opponent_id: int, *, before: datetime | None = None
) -> Record:
    """`team_id`'s record against `opponent_id` across all stored games, finals included."""
    return _record(head_to_head_games(conn, team_id, opponent_id, before=before), team_id)


def venue_games(
    conn: sqlite3.Connection, team_id: int, venue: str, *, before: datetime | None = None
) -> list[Game]:
    """`team_id`'s completed games at `venue`, oldest first, finals included."""
    return _completed_games(
        conn, "venue = ? AND ? IN (hteam_id, ateam_id)", (canonical(venue), team_id), before
    )


def venue_record(
    conn: sqlite3.Connection, team_id: int, venue: str, *, before: datetime | None = None
) -> Record:
    """`team_id`'s record at `venue` across all stored games, finals included."""
    return _record(venue_games(conn, team_id, venue, before=before), team_id)


def recent_games(
    conn: sqlite3.Connection,
    team_id: int,
    *,
    before: datetime,
    count: int,
    year: int | None = None,
) -> list[Game]:
    """`team_id`'s last `count` completed games before `before`, newest first, finals
    included; only games in `year` if it's given."""
    where = "? IN (hteam_id, ateam_id) AND start_unix < ?"
    params: tuple = (team_id, int(before.timestamp()))
    if year is not None:
        where, params = where + " AND year = ?", (*params, year)
    return db.games_where(
        conn,
        f"SELECT * FROM games WHERE complete = 100 AND {where}"
        " ORDER BY start_unix DESC, id DESC LIMIT ?",
        (*params, count),
    )


def streak(
    conn: sqlite3.Connection, team_id: int, year: int, *, through_round: int | None = None
) -> Streak | None:
    """`team_id`'s current run of identical results in `year` (None before their first game)."""
    where = "year = ? AND ? IN (hteam_id, ateam_id)"
    params: tuple = (year, team_id)
    if through_round is not None:
        where += " AND round <= ?"
        params = (*params, through_round)
    games = _completed_games(conn, where, params, None)
    if not games:
        return None
    results: list[Literal["W", "L", "D"]] = [_result_for(g, team_id) for g in reversed(games)]
    length = next((i for i, r in enumerate(results) if r != results[0]), len(results))
    return Streak(results[0], length)
