# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Streak" engine: tip the team on the longer winning streak (SPEC R21)."""

from __future__ import annotations

from awful.engines.base import Engine, Matchup, Prediction, register
from awful.queries import streak

# Predicted margin per point of streak difference. In 2017-2026 home-and-away games the
# team on the longer winning streak won by about 3.1 points per extra consecutive win.
POINTS_PER_WIN = 3
# Level streaks (often both zero): tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@register
class StreakEngine(Engine):
    name = "Streak"
    default_weight = 20
    description = (
        "Scores each team one point per consecutive win this season going into the round, "
        "and tips the higher score by 3 points per point of difference. Level scores go "
        "to the listed home team by 1 point."
    )

    def score(self, team_id: int, matchup: Matchup) -> int:
        """Consecutive wins this season before the matchup's round (0 after a loss or draw)."""
        run = streak(self.conn, team_id, matchup.year, through_round=matchup.round - 1)
        return run.length if run is not None and run.result == "W" else 0

    def predict(self, matchup: Matchup) -> Prediction:
        home = self.score(matchup.home_id, matchup)
        away = self.score(matchup.away_id, matchup)
        if home == away:
            return Prediction(matchup.home_id, margin=LEVEL_MARGIN)
        winner = matchup.home_id if home > away else matchup.away_id
        return Prediction(winner, margin=POINTS_PER_WIN * abs(home - away))
