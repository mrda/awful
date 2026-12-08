# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Head to Head" engine: tip the team with the better recent record (SPEC R22)."""

from __future__ import annotations

from awful.engines.base import Engine, Matchup, Prediction, register
from awful.queries import head_to_head_games

# A past meeting's weight halves for every HALF_LIFE_YEARS since it was played. A one-year
# half-life tipped 2019-2026 results best (59.4%, against 55.6% for unweighted counts).
HALF_LIFE_YEARS = 1.0
# Predicted margin as a share of the weighted average margin in past meetings
# (fitted to 2019-2026 results: 0.48).
MARGIN_FACTOR = 0.5
# No history, or a perfectly even one: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0

_SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


@register
class HeadToHeadEngine(Engine):
    name = "Head to Head"
    default_weight = 10
    description = (
        "Tips the team with the better record against its opponent, counting recent "
        "meetings more (a meeting's weight halves every year). The margin is half the "
        "weighted average margin of those meetings."
    )
    explanation = (
        ("Idea", "Some teams have the wood on others."),
        (
            "Tips",
            f"The team with the better record against this opponent across every stored "
            f"meeting, finals included. Recent meetings count more: a meeting's weight "
            f"halves every {HALF_LIFE_YEARS:g} year{'s' if HALF_LIFE_YEARS != 1 else ''}.",
        ),
        (
            "Margin",
            f"{MARGIN_FACTOR:g} times the weighted average margin of those meetings.",
        ),
        (
            "Level",
            f"No meetings, or a perfectly even record, go to the listed home team by "
            f"{LEVEL_MARGIN:g}.",
        ),
        ("Tuned", "Half-life and margin share chosen on 2019–2026 results."),
    )

    def predict(self, matchup: Matchup) -> Prediction:
        home, away = matchup.home_id, matchup.away_id
        score = 0.0  # weighted wins minus weighted losses, from the home team's view
        margin_sum = weight_sum = 0.0
        for game in head_to_head_games(self.conn, home, away, before=matchup.start):
            age = (matchup.start - game.start).total_seconds() / _SECONDS_PER_YEAR
            weight = 0.5 ** (age / HALF_LIFE_YEARS)
            margin = game.hscore - game.ascore
            if game.hteam_id != home:
                margin = -margin
            score += weight * ((margin > 0) - (margin < 0))
            margin_sum += weight * margin
            weight_sum += weight

        if abs(score) < 1e-9:
            return Prediction(home, margin=LEVEL_MARGIN)
        winner = home if score > 0 else away
        average = margin_sum / weight_sum if winner == home else -margin_sum / weight_sum
        return Prediction(winner, margin=max(LEVEL_MARGIN, MARGIN_FACTOR * average))
