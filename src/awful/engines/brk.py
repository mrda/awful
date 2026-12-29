# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Break" engine: tip the team that has had the longer rest (SPEC R23)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from awful import db
from awful.config import MELBOURNE
from awful.engines.base import Engine, Matchup, Prediction, register
from awful.rounds import dates_unconfirmed, round_games

# A team's first game of the season counts as coming off this many days' rest.
SEASON_START_REST_DAYS = 10
# Predicted margin per extra day of rest, fitted to 2018-2026 results (0.38). Rest barely
# predicts the margin (correlation 0.02), and byes no better, so margins are kept tiny:
# Break nudges close calls rather than adding noise.
POINTS_PER_DAY = 0.4
# The smallest margin the engine ever predicts (when rest differs by less than one day's worth).
LEVEL_MARGIN = 1.0


@register
class BreakEngine(Engine):
    name = "Break"
    default_weight = 8
    description = (
        "Tips the team with more days' rest since its last game (a team's first game of "
        "the season counts as 10 days), by 0.4 points per extra day. Equal rest gives no "
        "tip."
    )
    explanation = (
        ("Idea", "Better-rested teams should have fresher legs."),
        (
            "Tips",
            f"The team with more days since its last game. A team's first game of the "
            f"season counts as {SEASON_START_REST_DAYS} days' rest, so the first round is "
            f"level and gets no tip; a bye simply counts as extra days.",
        ),
        (
            "Margin",
            f"{POINTS_PER_DAY:g} points per extra day of rest (at least {LEVEL_MARGIN:g}). "
            "Deliberately small: rest has barely predicted results.",
        ),
        ("Level", "Equal rest gives no tip, so the other engines decide that game."),
        ("Dates", "No tip while a round's dates are still to be confirmed."),
    )

    def __init__(self, conn: sqlite3.Connection) -> None:
        super().__init__(conn)
        self._unconfirmed: dict[tuple[int, int], bool] = {}  # by (year, round)

    def unconfirmed(self, year: int, number: int) -> bool:
        """Whether the round's dates are only placeholders, so say nothing about rest."""
        key = (year, number)
        if key not in self._unconfirmed:
            self._unconfirmed[key] = dates_unconfirmed(round_games(self.conn, year, number))
        return self._unconfirmed[key]

    def rest_days(self, team_id: int, matchup: Matchup) -> int:
        """Whole days (Melbourne dates) since the team's previous game this season."""
        previous = db.games_where(
            self.conn,
            "SELECT * FROM games WHERE year = ? AND ? IN (hteam_id, ateam_id)"
            " AND start_unix < ? ORDER BY start_unix DESC LIMIT 1",
            (matchup.year, team_id, int(matchup.start.timestamp())),
        )
        if not previous:
            return SEASON_START_REST_DAYS
        return (_date(matchup.start) - _date(previous[0].start)).days

    def predict(self, matchup: Matchup) -> Prediction | None:
        if self.unconfirmed(matchup.year, matchup.round):
            return None
        home = self.rest_days(matchup.home_id, matchup)
        away = self.rest_days(matchup.away_id, matchup)
        if home == away:
            return None  # equal rest: favour neither, so Break stays out of the consensus
        winner = matchup.home_id if home > away else matchup.away_id
        return Prediction(winner, margin=max(LEVEL_MARGIN, POINTS_PER_DAY * abs(home - away)))


def _date(when: datetime):
    return when.astimezone(MELBOURNE).date()
