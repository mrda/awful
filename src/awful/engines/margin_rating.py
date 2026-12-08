# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Margin Rating" engine: rate teams from every margin this season at once (R27)."""

from __future__ import annotations

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register
from awful.squiggle import Game
from awful.venues import is_home_ground, travels

# Points a ground is worth: playing at your home ground against a team that isn't, and
# playing in your home region against a team that has travelled.
HOME_GROUND_POINTS = 6.0
TRAVEL_POINTS = 6.0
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
        ("Tuned", "Constants chosen by grid search on 2018–2026 results."),
    )

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self._names = {t.id: t.name for t in db.teams(conn)}
        self._games: dict[int, list[Game]] | None = None  # completed games by year
        self._finals: dict[int, dict[int, float]] = {}  # year -> end-of-season ratings
        self._solved: dict[tuple[int, int], dict[int, float]] = {}  # (year, games) -> ratings

    def advantage(self, home_id: int, away_id: int, venue: str) -> float:
        """Points the ground is worth to the listed home team (may be negative)."""
        home, away = self._names.get(home_id, ""), self._names.get(away_id, "")
        ground = is_home_ground(home, venue) - is_home_ground(away, venue)
        region = travels(away, venue) - travels(home, venue)
        return HOME_GROUND_POINTS * ground + TRAVEL_POINTS * region

    # --- ratings ---------------------------------------------------------------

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
        """Starting ratings for `year`: last season's final ratings, shrunk towards 0."""
        last = self._season(year - 1)
        if not last:
            return {}
        if year - 1 not in self._finals:
            self._finals[year - 1] = self._solve(year - 1, len(last))
        return {team: CARRY_OVER * r for team, r in self._finals[year - 1].items()}

    def _solve(self, year: int, count: int) -> dict[int, float]:
        """Ratings from the first `count` completed games of `year`, and the prior."""
        key = (year, count)
        if key in self._solved:
            return self._solved[key]
        prior = self._prior(year)
        games = self._season(year)[:count]
        teams = sorted({g.hteam_id for g in games} | {g.ateam_id for g in games} | set(prior))
        if not teams:
            return {}
        index = {team: i for i, team in enumerate(teams)}
        n = len(teams)
        # Normal equations of a ridge regression: margin = r_home - r_away + ground,
        # with each rating pulled towards its prior by PRIOR_GAMES games' worth.
        matrix = [[0.0] * n for _ in range(n)]
        rhs = [0.0] * n
        for i, team in enumerate(teams):
            matrix[i][i] = PRIOR_GAMES
            rhs[i] = PRIOR_GAMES * prior.get(team, 0.0)
        for g in games:
            h, a = index[g.hteam_id], index[g.ateam_id]
            residual = g.hscore - g.ascore - self.advantage(g.hteam_id, g.ateam_id, g.venue)
            matrix[h][h] += 1
            matrix[a][a] += 1
            matrix[h][a] -= 1
            matrix[a][h] -= 1
            rhs[h] += residual
            rhs[a] -= residual
        ratings = dict(zip(teams, _solve_linear(matrix, rhs), strict=True))
        self._solved[key] = ratings
        return ratings

    def ratings(self, matchup: Matchup) -> dict[int, float]:
        """Every team's rating going into `matchup`, from results before its kickoff."""
        games = self._season(matchup.year)
        count = sum(g.start < matchup.start for g in games)
        if count == 0:
            return self._prior(matchup.year)
        return self._solve(matchup.year, count)

    # --- tipping ---------------------------------------------------------------

    def predict(self, matchup: Matchup) -> Prediction:
        ratings = self.ratings(matchup)
        margin = (
            ratings.get(matchup.home_id, 0.0)
            - ratings.get(matchup.away_id, 0.0)
            + self.advantage(matchup.home_id, matchup.away_id, matchup.venue)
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
