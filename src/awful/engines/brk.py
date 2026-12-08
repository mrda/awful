# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Break" engine: tip the team that has had the longer rest (SPEC R23)."""

from __future__ import annotations

from datetime import datetime

from awful import db
from awful.config import MELBOURNE
from awful.engines.base import Engine, Matchup, Prediction, register

# A team's first game of the season counts as coming off this many days' rest.
SEASON_START_REST_DAYS = 10
# A break of at least this many days means the team is coming off a bye.
BYE_DAYS = 12
# Margins. Note: 2017-2026 results show little advantage from rest (the better-rested team
# won 51% of games, and teams off a bye 53%), so these are deliberately modest.
POINTS_PER_DAY = 1
BYE_BONUS = 6
# Equal rest: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@register
class BreakEngine(Engine):
    name = "Break"
    default_weight = 10
    description = (
        "Tips the team with more days' rest since its last game (a team's first game of "
        "the season counts as 10 days), by 1 point per extra day, plus 6 points if it is "
        "coming off a bye and its opponent isn't. Equal rest goes to the listed home team "
        "by 1 point."
    )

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

    def predict(self, matchup: Matchup) -> Prediction:
        home = self.rest_days(matchup.home_id, matchup)
        away = self.rest_days(matchup.away_id, matchup)
        if home == away:
            return Prediction(matchup.home_id, margin=LEVEL_MARGIN)
        winner = matchup.home_id if home > away else matchup.away_id
        rested, tired = max(home, away), min(home, away)
        margin = POINTS_PER_DAY * (rested - tired)
        if rested >= BYE_DAYS > tired:
            margin += BYE_BONUS
        return Prediction(winner, margin=margin)


def _date(when: datetime):
    return when.astimezone(MELBOURNE).date()
