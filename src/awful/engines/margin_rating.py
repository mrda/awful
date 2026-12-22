# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Margin Rating" engine: rate teams from every margin this season at once (R27)."""

from __future__ import annotations

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register
from awful.grounds import Fit, GroundModel
from awful.squiggle import Game
from awful.venues import is_home_ground, travels

# Points a ground is worth: playing at your home ground against a team that isn't, and
# playing in your home region against a team that has travelled.
HOME_GROUND_POINTS = 6.0
TRAVEL_POINTS = 6.0
# Use the ground advantage learned from the data (SPEC R41) instead of the two above.
# Off: walk-forward over 2019-2026 it tipped 17 fewer games right than the fixed points
# (1,095 v 1,112 of 1,575; not significant). Switch on to check again as seasons are added.
LEARNED_GROUND = False
# How strongly ratings are pulled towards their starting point (last season's rating,
# shrunk towards zero), in games' worth of evidence. Early in a season this keeps the
# ratings sensible; by mid-season this season's results dominate.
PRIOR_GAMES = 12.0
# Share of last season's final rating a team starts the new season with.
CARRY_OVER = 0.6
# These four were chosen by grid search over 2018-2026 (2017 has no previous season to
# start from): 70.4% of tips right.

# Level ratings and no ground advantage: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@register
class MarginRatingEngine(Engine):
    name = "Margin Rating"
    default_weight = 25
    description = (
        "Gives every team a rating in points that best explains all of this season's "
        "margins at once, allowing for the ground, so wins over strong teams count for "
        "more. Tips the higher-rated team by the difference."
    )
    explanation = (
        ("Idea", "Rate teams by the margins they've produced, allowing for who they played."),
        (
            "Ratings",
            "Gives every team a rating in points so that, across all of this season's "
            "games so far (finals included), home rating − away rating + ground explains "
            "each margin as closely as possible. Beating a strong team therefore counts for "
            "more than beating a weak one.",
        ),
        (
            "Start",
            f"Each team starts the season at {CARRY_OVER:.0%} of last season's final "
            f"rating, worth {PRIOR_GAMES:g} games of results, so early ratings don't swing "
            f"wildly.",
        ),
        (
            "Ground",
            f"{HOME_GROUND_POINTS:g} points for playing at your home ground against a team "
            f"that isn't, and {TRAVEL_POINTS:g} for playing in your home region against a "
            f"team that has travelled.",
        ),
        ("Tips", "The higher-rated team once the ground is allowed for, by the difference."),
    )

    # How strongly ratings are pulled towards their prior, and how much of last season's
    # rating carries over: the module constants, which a subclass may replace.
    prior_games = PRIOR_GAMES
    carry_over = CARRY_OVER

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self._names = {t.id: t.name for t in db.teams(conn)}
        self._games: dict[int, list[Game]] | None = None  # completed games by year
        # Ratings by (year, games counted, ground fit): the fit is the one for the game
        # being tipped, so past games are judged with what was known then.
        self._solved: dict[tuple[int, int, tuple[int, int] | None], dict[int, float]] = {}
        self._grounds = GroundModel(conn) if LEARNED_GROUND else None

    def advantage(self, home_id: int, away_id: int, venue: str, fit: Fit | None = None) -> float:
        """Points the ground is worth to the listed home team (may be negative): the learned
        advantage from `fit` if given, else the fixed bonuses."""
        if fit is not None:
            return fit.advantage(home_id, away_id, venue)
        home, away = self._names.get(home_id, ""), self._names.get(away_id, "")
        ground = is_home_ground(home, venue) - is_home_ground(away, venue)
        region = travels(away, venue) - travels(home, venue)
        return HOME_GROUND_POINTS * ground + TRAVEL_POINTS * region

    # --- ratings ---------------------------------------------------------------

    def margin(self, game: Game) -> float:
        """The home team's margin in a completed game, as the ratings learn from it."""
        return game.hscore - game.ascore

    def _season(self, year: int) -> list[Game]:
        if self._games is None:
            self._games = {}
            for game in db.games_where(
                self.conn,
                "SELECT * FROM games WHERE complete = 100 AND hteam_id IS NOT NULL"
                " AND ateam_id IS NOT NULL ORDER BY start_unix, id",
            ):
                self._games.setdefault(game.year, []).append(game)
        return self._games.get(year, [])

    def _prior(self, year: int) -> dict[int, float]:
        """Starting ratings for `year`: last season's final ratings, shrunk towards 0.

        Last season's games are judged with the ground advantage known as `year` starts."""
        last = self._season(year - 1)
        if not last:
            return {}
        fit = self._grounds.season_start(year) if self._grounds is not None else None
        final = self._solve(year - 1, len(last), fit)
        return {team: self.carry_over * r for team, r in final.items()}

    def _solve(self, year: int, count: int, fit: Fit | None) -> dict[int, float]:
        """Ratings from the first `count` completed games of `year`, and the prior."""
        key = (year, count, fit.key if fit is not None else None)
        if key in self._solved:
            return self._solved[key]
        prior = self._prior(year)
        games = self._season(year)[:count]
        played = {t for g in games for t in (g.hteam_id, g.ateam_id) if t is not None}
        teams = sorted(played | set(prior))
        if not teams:
            return {}
        index = {team: i for i, team in enumerate(teams)}
        n = len(teams)
        # Normal equations of a ridge regression: margin = r_home - r_away + ground,
        # with each rating pulled towards its prior by prior_games games' worth.
        matrix = [[0.0] * n for _ in range(n)]
        rhs = [0.0] * n
        for i, team in enumerate(teams):
            matrix[i][i] = self.prior_games
            rhs[i] = self.prior_games * prior.get(team, 0.0)
        for g in games:
            assert g.hteam_id is not None and g.ateam_id is not None  # the query's guarantee
            h, a = index[g.hteam_id], index[g.ateam_id]
            residual = self.margin(g) - self.advantage(g.hteam_id, g.ateam_id, g.venue, fit)
            matrix[h][h] += 1
            matrix[a][a] += 1
            matrix[h][a] -= 1
            matrix[a][h] -= 1
            rhs[h] += residual
            rhs[a] -= residual
        ratings = dict(zip(teams, _solve_linear(matrix, rhs), strict=True))
        self._solved[key] = ratings
        return ratings

    def _fit(self, matchup: Matchup) -> Fit | None:
        if self._grounds is None:
            return None
        return self._grounds.at(matchup.year, matchup.round, matchup.start)

    def ratings(self, matchup: Matchup) -> dict[int, float]:
        """Every team's rating going into `matchup`, from results before its kickoff."""
        games = self._season(matchup.year)
        count = sum(g.start < matchup.start for g in games)
        fit = self._fit(matchup)
        if count == 0:
            return self._prior(matchup.year)
        return self._solve(matchup.year, count, fit)

    # --- tipping ---------------------------------------------------------------

    def predict(self, matchup: Matchup) -> Prediction:
        ratings = self.ratings(matchup)
        margin = (
            ratings.get(matchup.home_id, 0.0)
            - ratings.get(matchup.away_id, 0.0)
            + self.advantage(matchup.home_id, matchup.away_id, matchup.venue, self._fit(matchup))
        )
        winner = matchup.home_id if margin >= 0 else matchup.away_id
        return Prediction(winner, margin=max(LEVEL_MARGIN, abs(margin)))


def _solve_linear(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve matrix · x = rhs by Gaussian elimination (the matrix is positive definite)."""
    n = len(rhs)
    a = [row[:] + [b] for row, b in zip(matrix, rhs, strict=True)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        a[col], a[pivot] = a[pivot], a[col]
        for row in range(col + 1, n):
            factor = a[row][col] / a[col][col]
            if factor:
                for k in range(col, n + 1):
                    a[row][k] -= factor * a[col][k]
    x = [0.0] * n
    for row in range(n - 1, -1, -1):
        x[row] = (a[row][n] - sum(a[row][k] * x[k] for k in range(row + 1, n))) / a[row][row]
    return x
