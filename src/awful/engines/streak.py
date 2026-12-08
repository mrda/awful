# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Streak" engine: tip the team on the better run of results (SPEC R21)."""

from __future__ import annotations

from awful.engines.base import Engine, Matchup, Prediction, register
from awful.queries import streak

# Predicted margin per point of streak difference, fitted to 2018-2026 results (2.8).
# Counting losing runs as well as winning ones made streaks a much better guide to the
# margin (correlation 0.32, against 0.21 for winning runs alone).
POINTS_PER_WIN = 2.8
# Level streaks (often both zero): tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@register
class StreakEngine(Engine):
    name = "Streak"
    default_weight = 10
    description = (
        "Scores each team +1 per consecutive win or -1 per consecutive loss this season "
        "going into the round, and tips the higher score by 2.8 points per point of "
        "difference. Level scores go to the listed home team by 1 point."
    )

    def score(self, team_id: int, matchup: Matchup) -> int:
        """The team's current run this season before the matchup's round: +n for n wins in
        a row, -n for n losses in a row, 0 after a draw or before its first game."""
        run = streak(self.conn, team_id, matchup.year, through_round=matchup.round - 1)
        if run is None:
            return 0
        return {"W": run.length, "L": -run.length}.get(run.result, 0)

    def predict(self, matchup: Matchup) -> Prediction:
        home = self.score(matchup.home_id, matchup)
        away = self.score(matchup.away_id, matchup)
        if home == away:
            return Prediction(matchup.home_id, margin=LEVEL_MARGIN)
        winner = matchup.home_id if home > away else matchup.away_id
        return Prediction(winner, margin=max(LEVEL_MARGIN, POINTS_PER_WIN * abs(home - away)))
