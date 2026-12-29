# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Which round to show (SPEC R5, R10)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from awful import db
from awful.config import MELBOURNE
from awful.squiggle import Game
from awful.venues import zone


@dataclass(frozen=True, slots=True)
class Round:
    year: int
    number: int
    name: str
    games: list[Game]
    off_season: bool = False  # True when showing next season's first round (R5)

    @property
    def is_complete(self) -> bool:
        return all(g.is_complete for g in self.games)


def round_games(conn: sqlite3.Connection, year: int, number: int) -> list[Game]:
    """Home-and-away games for a round, in start order."""
    return db.games_where(
        conn,
        "SELECT * FROM games WHERE year = ? AND round = ? AND is_final = 0 ORDER BY start_unix, id",
        (year, number),
    )


def get_round(conn: sqlite3.Connection, year: int, number: int) -> Round | None:
    if max(year, number) >= 2**63:  # more than SQLite can look up
        return None
    games = round_games(conn, year, number)
    if not games:
        return None
    return Round(year, number, games[0].roundname, games)


def dates_unconfirmed(games: list[Game]) -> bool:
    """Whether a round's start times are only placeholders.

    Until the AFL sets a round's dates, Squiggle gives every game in it the same day at
    noon, ground time, with nothing to say so. No real round has ever looked like that.
    """
    if len(games) < 2 or any(g.complete for g in games):
        return False
    starts = [g.start.astimezone(zone(g.venue)) for g in games]
    noon = all((s.hour, s.minute) == (12, 0) for s in starts)
    return noon and len({s.date() for s in starts}) == 1


def current_round_number(conn: sqlite3.Connection, year: int) -> int | None:
    """Earliest home-and-away round in `year` with unplayed games (R10)."""
    return conn.execute(
        "SELECT MIN(round) FROM games WHERE year = ? AND is_final = 0 AND complete < 100",
        (year,),
    ).fetchone()[0]


def first_round_number(conn: sqlite3.Connection, year: int) -> int | None:
    """The Opening Round (0) if `year` has one, otherwise Round 1."""
    return conn.execute(
        "SELECT MIN(round) FROM games WHERE year = ? AND is_final = 0", (year,)
    ).fetchone()[0]


def season_year(now: datetime | None = None) -> int:
    return (now or datetime.now(UTC)).astimezone(MELBOURNE).year


def round_to_show(conn: sqlite3.Connection, now: datetime | None = None) -> Round | None:
    """The round plain `awful` should show (R5).

    During the season: the current round. Otherwise: the first round of next season if
    its fixture is out. None means there's no round to show, so show engine history.
    """
    year = season_year(now)
    number = current_round_number(conn, year)
    if number is not None:
        return get_round(conn, year, number)
    first = first_round_number(conn, year + 1)
    if first is not None:
        upcoming = get_round(conn, year + 1, first)
        if upcoming is None:
            return None
        return Round(upcoming.year, upcoming.number, upcoming.name, upcoming.games, True)
    return None
