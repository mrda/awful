# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Load and refresh the local database from Squiggle (SPEC R1, R2, R11)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from awful import db
from awful.config import HISTORY_SEASONS, MELBOURNE
from awful.squiggle import SquiggleClient, SquiggleError


@dataclass
class SyncResult:
    years_fetched: list[int] = field(default_factory=list)
    games_stored: int = 0
    error: str | None = None  # set if Squiggle could not be reached part-way

    @property
    def ok(self) -> bool:
        return self.error is None


def sync(
    conn: sqlite3.Connection,
    client: SquiggleClient,
    *,
    now: datetime | None = None,
    on_season: Callable[[int], None] | None = None,
) -> SyncResult:
    """Bring the database up to date.

    Fetches the current season and next season's fixture (if published), plus any of the
    last HISTORY_SEASONS completed seasons not already stored in full. Completed seasons
    already stored are never re-fetched, except once if they were stored without goals
    and behinds. Each season is committed as it arrives, so an
    interrupted load resumes where it left off.

    Network failures, and an empty answer for a season already stored, are reported in the
    result rather than raised; whatever was stored beforehand is left intact.
    """
    now = now or datetime.now(UTC)
    year = now.astimezone(MELBOURNE).year
    result = SyncResult()

    def fetch(season: int) -> None:
        if db.is_season_complete(conn, season) and db.has_shots(conn, season):
            return
        if on_season:
            on_season(season)
        games = client.games(season)
        if not games and db.has_season(conn, season):
            # Storing this would delete the season: more likely a fault than the truth.
            raise SquiggleError(f"Squiggle returned no games for {season}")
        with conn:
            db.replace_season(conn, season, games)
        if games:  # next season's fixture may not be out yet
            result.years_fetched.append(season)
        result.games_stored += len(games)

    try:
        with conn:
            db.upsert_teams(conn, client.teams())
        fetch(year + 1)
        fetch(year)
        newest_complete = year if db.is_season_complete(conn, year) else year - 1
        for season in range(newest_complete, newest_complete - HISTORY_SEASONS, -1):
            fetch(season)
    except SquiggleError as exc:
        result.error = str(exc)
        return result

    with conn:
        db.set_last_sync(conn, now)
    return result
