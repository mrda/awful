# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Ladder" engine: tip the team higher on the ladder (SPEC R7)."""

from __future__ import annotations

import math

from awful.engines.base import Engine, Matchup, Prediction, register
from awful.ladder import ladder

# Rounds that use the previous season's final ladder: the Opening Round and Round 1.
FIRST_ROUNDS = (0, 1)


@register
class LadderEngine(Engine):
    name = "Ladder"
    description = "Tips the team higher on the ladder going into the round."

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
        home = positions.get(matchup.home_id, math.inf)
        away = positions.get(matchup.away_id, math.inf)
        return Prediction(matchup.away_id if away < home else matchup.home_id)
