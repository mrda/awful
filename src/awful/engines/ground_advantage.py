# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Ground Advantage" engine: tip the team with the better record at the ground."""

from __future__ import annotations

from awful.engines.base import Engine, Matchup, Prediction, register
from awful.queries import venue_games

# A past game's weight halves for every HALF_LIFE_YEARS since it was played. A one-year
# half-life tipped 2019-2026 results best (64.5%, against 58.2% for unweighted records).
HALF_LIFE_YEARS = 1.0
# Each team's record at the ground is pulled towards 50% with the weight of this many
# games, so a team with two wins from two visits isn't treated as unbeatable there.
PRIOR_GAMES = 5.0
# Predicted margin in points per percentage point of difference in win rate at the
# ground, fitted to 2019-2026 results (0.89).
POINTS_PER_PERCENT = 0.9
# Level records (often two teams new to a ground): tip the listed home team by 1 point.
LEVEL_MARGIN = 1.0

_SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


@register
class GroundAdvantageEngine(Engine):
    name = "Ground Advantage"
    default_weight = 0
    description = (
        "Tips the team with the better winning percentage at this ground, counting "
        "recent games more (a game's weight halves every year) and pulling small samples "
        "towards 50%."
    )
    explanation = (
        ("Idea", "Some teams love playing at a ground; others hate it."),
        (
            "Tips",
            f"The team with the better winning percentage at this ground across every "
            f"stored game there, finals included, draws counting as half a win. Recent "
            f"games count more: a game's weight halves every {HALF_LIFE_YEARS:g} "
            f"year{'s' if HALF_LIFE_YEARS != 1 else ''}.",
        ),
        (
            "Small samples",
            f"Each record starts from 50% with the weight of {PRIOR_GAMES:g} games, so a "
            f"few visits don't decide it.",
        ),
        (
            "Margin",
            f"{POINTS_PER_PERCENT:g} points per percentage point of difference.",
        ),
        ("Level", f"Level records go to the listed home team by {LEVEL_MARGIN:g}."),
    )

    def win_rate(self, team_id: int, matchup: Matchup) -> float:
        """The team's recency-weighted winning share at the matchup's ground, 0-1."""
        wins = played = 0.0
        for game in venue_games(self.conn, team_id, matchup.venue, before=matchup.start):
            age = (matchup.start - game.start).total_seconds() / _SECONDS_PER_YEAR
            weight = 0.5 ** (age / HALF_LIFE_YEARS)
            played += weight
            if game.is_draw:
                wins += weight / 2
            elif game.winner_id == team_id:
                wins += weight
        return (wins + PRIOR_GAMES / 2) / (played + PRIOR_GAMES)

    def predict(self, matchup: Matchup) -> Prediction:
        home = self.win_rate(matchup.home_id, matchup)
        away = self.win_rate(matchup.away_id, matchup)
        if abs(home - away) < 1e-9:
            return Prediction(matchup.home_id, margin=LEVEL_MARGIN)
        winner = matchup.home_id if home > away else matchup.away_id
        margin = POINTS_PER_PERCENT * 100 * abs(home - away)
        return Prediction(winner, margin=max(LEVEL_MARGIN, margin))
