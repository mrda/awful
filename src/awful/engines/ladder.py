# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Ladder" engine: tip the team higher on the ladder (SPEC R7)."""

from __future__ import annotations

from awful.engines.base import Engine, Matchup, Prediction, register
from awful.ladder import ladder

# Rounds that use the previous season's final ladder: the Opening Round and Round 1.
FIRST_ROUNDS = (0, 1)

# Predicted margin per ladder position between the teams. Fitted to 2018-2026
# home-and-away results: about 2.1 points per position going into a round, but only
# about 1 point when relying on last season's ladder.
POINTS_PER_POSITION = 2
FIRST_ROUNDS_POINTS_PER_POSITION = 1


@register
class LadderEngine(Engine):
    name = "Ladder"
    default_weight = 50
    description = (
        "Tips the team higher on the ladder going into the round, by 2 points per "
        "ladder position (1 point per position in the first two rounds)."
    )

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self._positions: dict[tuple[int, int | None], dict[int, int]] = {}

    def positions(self, matchup: Matchup) -> dict[int, int]:
        """Ladder positions going into the matchup's round."""
        if matchup.round in FIRST_ROUNDS:
            key = (matchup.year - 1, None)  # last season's final ladder
        else:
            key = (matchup.year, matchup.round - 1)
        if key not in self._positions:
            self._positions[key] = {e.team_id: e.position for e in ladder(self.conn, *key)}
        return self._positions[key]

    def predict(self, matchup: Matchup) -> Prediction:
        positions = self.positions(matchup)
        # Teams missing from the ladder (e.g. a new club) rank last; ties go to the home team.
        last = len(positions) + 1
        home = positions.get(matchup.home_id)
        away = positions.get(matchup.away_id)
        if home is None and away is None:
            return Prediction(matchup.home_id)
        home, away = home or last, away or last
        winner = matchup.away_id if away < home else matchup.home_id
        rate = (
            FIRST_ROUNDS_POINTS_PER_POSITION
            if matchup.round in FIRST_ROUNDS
            else POINTS_PER_POSITION
        )
        return Prediction(winner, margin=max(1, rate * abs(home - away)))
