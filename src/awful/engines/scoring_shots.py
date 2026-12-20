# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Scoring Shots" engine: Margin Rating, learning from shots at goal as well as points.

Kicking accuracy swings a lot from game to game, and mostly by luck, so how many shots a
team made (goals + behinds) says more about how well it played than its final score
does. This engine rates teams exactly as Margin Rating does (R27), but each game's
margin is half the real margin and half the margin its scoring shots were worth.
"""

from __future__ import annotations

from awful.engines.base import register
from awful.engines.margin_rating import HOME_GROUND_POINTS, TRAVEL_POINTS, MarginRatingEngine
from awful.squiggle import Game

# What a scoring shot is worth on average: points per shot over 2017-2026 (3.64).
POINTS_PER_SHOT = 3.6
# Share of each game's margin taken from its scoring shots; the rest is the real margin.
SHOTS_SHARE = 0.5
# Ratings are pulled towards their starting point with this many games' worth of
# evidence, and a team starts the season with this share of last season's rating.
PRIOR_GAMES = 6.0
CARRY_OVER = 0.8
# These three were chosen by grid search over 2018-2026: 1,248 of 1,773 tips right
# (70.4%, level with Margin Rating's 1,249) with a mean margin error of 25.9 points
# (Margin Rating 26.2). Results were flat across nearby values (1,244-1,249).


@register
class ScoringShotsEngine(MarginRatingEngine):
    name = "Scoring Shots"
    default_weight = 0
    description = (
        "Rates teams like Margin Rating, but learns from scoring shots (goals + behinds) "
        "as well as points, because kicking accuracy is largely luck. Tips the "
        "higher-rated team by the difference."
    )
    explanation = (
        ("Idea", "Shots at goal show how well a team played; goal kicking is partly luck."),
        (
            "Margins",
            f"Each game counts as {1 - SHOTS_SHARE:.0%} its real margin and "
            f"{SHOTS_SHARE:.0%} its scoring-shot margin, at {POINTS_PER_SHOT:g} points a "
            f"shot: winning 14.6 (90) to 10.10 (70), with 20 shots each, counts as a 10-point "
            f"win, not 20.",
        ),
        (
            "Ratings",
            "Gives every team a rating in points so that, across all of this season's "
            "games so far (finals included), home rating − away rating + ground explains "
            "those margins as closely as possible, as Margin Rating does.",
        ),
        (
            "Start",
            f"Each team starts the season at {CARRY_OVER:.0%} of last season's final "
            f"rating, worth {PRIOR_GAMES:g} games of results.",
        ),
        (
            "Ground",
            f"{HOME_GROUND_POINTS:g} points for playing at your home ground against a team "
            f"that isn't, and {TRAVEL_POINTS:g} for playing in your home region against a "
            f"team that has travelled.",
        ),
        ("Tips", "The higher-rated team once the ground is allowed for, by the difference."),
    )
    prior_games = PRIOR_GAMES
    carry_over = CARRY_OVER

    def margin(self, game: Game) -> float:
        points = game.hscore - game.ascore
        if (known := game.goals_behinds) is None:
            return points  # goals and behinds unknown: the real margin is all there is
        (hg, hb), (ag, ab) = known
        shots = hg + hb - ag - ab
        return SHOTS_SHARE * POINTS_PER_SHOT * shots + (1 - SHOTS_SHARE) * points
