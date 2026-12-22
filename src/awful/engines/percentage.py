# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Percentage" engine: tip the team with the better season percentage (R29)."""

from __future__ import annotations

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register
from awful.squiggle import Game

# Last season's scoring counts as this many games' worth at the start of a season, so a
# team's percentage after one or two games isn't decided by a single blowout. Eight
# games tipped 2018-2026 best (66.4%, against 65.9% for none).
PRIOR_GAMES = 8.0
# Predicted margin in points per percentage point of difference, fitted to 2018-2026
# results (0.74).
POINTS_PER_PERCENT = 0.74
# Level percentages: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@register
class PercentageEngine(Engine):
    name = "Percentage"
    default_weight = 7
    description = (
        "Tips the team with the better percentage (points for as a share of points "
        "against) in this season's home-and-away games, starting from last season's "
        "scoring. Higher-scoring teams have the capacity to win more often."
    )
    explanation = (
        ("Idea", "Higher-scoring teams have the capacity to win more often."),
        (
            "Tips",
            "The team with the better percentage (points for as a percentage of points "
            "against) in this season's home-and-away games so far.",
        ),
        (
            "Start",
            f"Each team's scoring from last season counts as {PRIOR_GAMES:g} games' worth, "
            "so one blowout early in the season doesn't decide it.",
        ),
        (
            "Margin",
            f"{POINTS_PER_PERCENT:g} points per percentage point of difference.",
        ),
        ("Level", f"Level percentages go to the listed home team by {LEVEL_MARGIN:g}."),
    )

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self._games: dict[int, list[Game]] | None = None  # completed H&A games by year
        self._totals: dict[tuple[int, int], dict[int, tuple[float, float, int]]] = {}

    def _season(self, year: int) -> list[Game]:
        if self._games is None:
            self._games = {}
            for game in db.games_where(
                self.conn,
                "SELECT * FROM games WHERE complete = 100 AND is_final = 0"
                " AND hteam_id IS NOT NULL AND ateam_id IS NOT NULL ORDER BY start_unix, id",
            ):
                self._games.setdefault(game.year, []).append(game)
        return self._games.get(year, [])

    def _tally(self, year: int, count: int) -> dict[int, tuple[float, float, int]]:
        """Points for, points against and games for each team in `year`'s first `count`."""
        key = (year, count)
        if key not in self._totals:
            totals: dict[int, tuple[float, float, int]] = {}
            for g in self._season(year)[:count]:
                assert g.hteam_id is not None and g.ateam_id is not None  # the query's guarantee
                for team, scored, conceded in (
                    (g.hteam_id, g.hscore, g.ascore),
                    (g.ateam_id, g.ascore, g.hscore),
                ):
                    pf, pa, n = totals.get(team, (0.0, 0.0, 0))
                    totals[team] = (pf + scored, pa + conceded, n + 1)
            self._totals[key] = totals
        return self._totals[key]

    def percentage(self, team_id: int, matchup: Matchup) -> float | None:
        """The team's percentage going into `matchup` (None with nothing to go on)."""
        games = self._season(matchup.year)
        count = sum(g.start < matchup.start for g in games)
        pf, pa, _ = self._tally(matchup.year, count).get(team_id, (0.0, 0.0, 0))
        last = self._tally(matchup.year - 1, len(self._season(matchup.year - 1)))
        if team_id in last:  # add last season's scoring, PRIOR_GAMES games' worth
            last_pf, last_pa, last_n = last[team_id]
            pf += PRIOR_GAMES * last_pf / last_n
            pa += PRIOR_GAMES * last_pa / last_n
        if not pa:
            return None
        return 100 * pf / pa

    def predict(self, matchup: Matchup) -> Prediction:
        home = self.percentage(matchup.home_id, matchup) or 100.0
        away = self.percentage(matchup.away_id, matchup) or 100.0
        gap = home - away
        if abs(gap) < 1e-9:
            return Prediction(matchup.home_id, margin=LEVEL_MARGIN)
        winner = matchup.home_id if gap > 0 else matchup.away_id
        return Prediction(winner, margin=max(LEVEL_MARGIN, POINTS_PER_PERCENT * abs(gap)))
