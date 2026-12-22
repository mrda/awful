# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Elo" engine: tip the team with the higher Elo rating (SPEC R26)."""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register
from awful.grounds import GroundModel
from awful.venues import is_home_ground, travels

# Every team starts at the average rating; ratings only move relative to each other.
AVERAGE = 1500.0
# How far one game moves a rating: K x (actual result - expected result).
K = 60.0
# A result counts as a margin-weighted score between 0 and 1 rather than a plain
# win or loss: a win by MARGIN_SCALE points counts as about 0.91.
MARGIN_SCALE = 60.0
# Rating points added for playing at your home ground against a team that isn't, and
# for playing in your home region against a team that has travelled.
HOME_GROUND_BONUS = 40.0
TRAVEL_BONUS = 40.0
# Use the ground advantage learned from the data (SPEC R41) instead of the two bonuses.
# Off: walk-forward over 2019-2026 it tipped 9 fewer games right than the fixed bonuses
# (1,096 v 1,105 of 1,575; not significant). Switch on to check again as seasons are added.
LEARNED_GROUND = False
# Between seasons each rating moves this share of the way back to average.
SEASON_REGRESSION = 0.2
# Predicted margin per rating point of advantage, fitted to 2018-2026 results (0.166).
POINTS_PER_RATING = 0.17
# K, MARGIN_SCALE, the bonuses and SEASON_REGRESSION were chosen by grid search over
# 2018-2026 (2017 warms the ratings up): 69.3% of tips right, within ~0.5% of the best.
# Level ratings and no ground advantage: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@dataclass(frozen=True, slots=True)
class _Rating:
    start_unix: int  # kickoff of the game that produced this rating
    year: int
    rating: float


@register
class EloEngine(Engine):
    name = "Elo"
    default_weight = 12
    description = (
        "Rates every team from its results, moving ratings more for bigger wins and "
        "upsets, with a bonus for playing at home and a partial reset each season. Tips "
        "the higher-rated team after allowing for the ground."
    )
    explanation = (
        (
            "Idea",
            "A running rating for every team, the classic chess method adapted for football.",
        ),
        (
            "Ratings",
            f"Every team starts at {AVERAGE:g}. After each game, finals included, both "
            f"ratings move by {K:g} × (result − expected result): the result counts bigger "
            f"wins for more, and the expected result comes from the rating gap, so upsets "
            f"move ratings most. Between seasons each rating moves "
            f"{SEASON_REGRESSION:.0%} of the way back to {AVERAGE:g}.",
        ),
        (
            "Ground",
            f"{HOME_GROUND_BONUS:g} rating points for playing at your home ground against "
            f"a team that isn't, and {TRAVEL_BONUS:g} for playing in your home region "
            f"against a team that has travelled.",
        ),
        ("Tips", "The higher-rated team once the ground is allowed for."),
        ("Margin", f"{POINTS_PER_RATING:g} points per rating point of difference."),
    )

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self._names = {t.id: t.name for t in db.teams(conn)}
        self._history: dict[int, list[_Rating]] | None = None
        self._grounds = GroundModel(conn) if LEARNED_GROUND else None

    # --- ratings ---------------------------------------------------------------

    def _advantage(
        self, home_id: int, away_id: int, venue: str, when: tuple[int, int, datetime] | None = None
    ) -> float:
        """Rating points the ground is worth to the listed home team (may be negative).

        `when` is the game's (year, round, kickoff), for the learned advantage."""
        if self._grounds is not None and when is not None:
            fit = self._grounds.at(*when)
            return fit.advantage(home_id, away_id, venue) / POINTS_PER_RATING
        home, away = self._names.get(home_id, ""), self._names.get(away_id, "")
        ground = is_home_ground(home, venue) - is_home_ground(away, venue)
        region = travels(away, venue) - travels(home, venue)
        return HOME_GROUND_BONUS * ground + TRAVEL_BONUS * region

    def _build(self) -> dict[int, list[_Rating]]:
        """Replay every stored result, oldest first, recording each team's rating."""
        history: dict[int, list[_Rating]] = {}
        games = db.games_where(
            self.conn,
            "SELECT * FROM games WHERE complete = 100 AND hteam_id IS NOT NULL"
            " AND ateam_id IS NOT NULL ORDER BY start_unix, id",
        )
        for game in games:
            assert game.hteam_id is not None and game.ateam_id is not None  # the query's guarantee
            home = _carried(history.get(game.hteam_id), game.year)
            away = _carried(history.get(game.ateam_id), game.year)
            when = (game.year, game.round, game.start)
            gap = home - away + self._advantage(game.hteam_id, game.ateam_id, game.venue, when)
            change = K * (_score(game.hscore - game.ascore) - _expected(gap))
            start = int(game.start.timestamp())
            history.setdefault(game.hteam_id, []).append(_Rating(start, game.year, home + change))
            history.setdefault(game.ateam_id, []).append(_Rating(start, game.year, away - change))
        return history

    def rating(self, team_id: int, matchup: Matchup) -> float:
        """The team's rating going into `matchup`, from results before its kickoff."""
        if self._history is None:
            self._history = self._build()
        ratings = self._history.get(team_id, [])
        before = bisect_left(ratings, int(matchup.start.timestamp()), key=lambda r: r.start_unix)
        return _carried(ratings[:before], matchup.year)

    # --- tipping ---------------------------------------------------------------

    def predict(self, matchup: Matchup) -> Prediction:
        gap = (
            self.rating(matchup.home_id, matchup)
            - self.rating(matchup.away_id, matchup)
            + self._advantage(
                matchup.home_id,
                matchup.away_id,
                matchup.venue,
                (matchup.year, matchup.round, matchup.start),
            )
        )
        winner = matchup.home_id if gap >= 0 else matchup.away_id
        margin = max(LEVEL_MARGIN, abs(gap) * POINTS_PER_RATING)
        return Prediction(winner, confidence=_expected(abs(gap)), margin=margin)


def _carried(ratings: list[_Rating] | None, year: int) -> float:
    """A team's latest rating, regressed towards average for each season since."""
    if not ratings:
        return AVERAGE
    last = ratings[-1]
    seasons = max(0, year - last.year)
    return AVERAGE + (last.rating - AVERAGE) * (1 - SEASON_REGRESSION) ** seasons


def _expected(gap: float) -> float:
    """Chance of winning with a `gap`-point rating advantage."""
    return 1 / (1 + 10 ** (-gap / 400))


def _score(margin: float) -> float:
    """A result as a number between 0 (heavy loss) and 1 (heavy win); a draw is 0.5."""
    return 1 / (1 + math.exp(-margin * math.log(10) / MARGIN_SCALE))
