# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Ladder" engine: tip the team higher on the ladder (SPEC R7)."""

from __future__ import annotations

from awful.engines.base import Engine, Matchup, Prediction, register
from awful.ladder import ladder

# Rounds that use the previous season's final ladder: the Opening Round and Round 1.
FIRST_ROUNDS = (0, 1)

# Predicted margin per ladder position between the teams, fitted to 2018-2026
# home-and-away results by stage of the season (correlation with the margin: 0.18 in the
# first two rounds, 0.25 in Rounds 2-5 and 0.45 from Round 6).
FIRST_ROUNDS_POINTS_PER_POSITION = 0.9  # last season's ladder: a weak guide
EARLY_ROUNDS = range(2, 6)
EARLY_POINTS_PER_POSITION = 1.3  # only a few games in
POINTS_PER_POSITION = 2.5  # Round 6 onwards


@register
class LadderEngine(Engine):
    name = "Ladder"
    default_weight = 3
    description = (
        "Tips the team higher on the ladder going into the round, by 2.5 points per "
        "ladder position from Round 6 (1.3 in Rounds 2-5, and 0.9 in the first two "
        "rounds, which use last season's ladder)."
    )
    explanation = (
        ("Idea", "Teams higher on the ladder are usually better teams."),
        (
            "Tips",
            "The team higher on the premiership ladder going into the round (4 points a "
            "win, 2 a draw, then percentage). In the Opening Round and Round 1 it uses last "
            "season's final ladder; a team with no position there, such as a new club, "
            "ranks last.",
        ),
        (
            "Margin",
            f"{POINTS_PER_POSITION:g} points per ladder position between the teams from "
            f"Round 6, {EARLY_POINTS_PER_POSITION:g} in Rounds 2–5 and "
            f"{FIRST_ROUNDS_POINTS_PER_POSITION:g} in the first two rounds, when the ladder "
            "says less.",
        ),
        ("Level", "Teams on the same position go to the listed home team."),
        ("Tuned", "Points per position fitted to 2018–2026 results, by stage of season."),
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
        if matchup.round in FIRST_ROUNDS:
            rate = FIRST_ROUNDS_POINTS_PER_POSITION
        elif matchup.round in EARLY_ROUNDS:
            rate = EARLY_POINTS_PER_POSITION
        else:
            rate = POINTS_PER_POSITION
        return Prediction(winner, margin=max(1, rate * abs(home - away)))
