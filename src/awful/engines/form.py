# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Form" engine: tip the team with the better recent margins (SPEC R28)."""

from __future__ import annotations

from bisect import bisect_left

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register

# How many of a team's most recent games count, across seasons and finals included.
# 12, not 8: chosen each season from 2019 on when tuned only on the seasons before it,
# and it tips 66.4% of 2017-2026 games against 65.5% for 8 (walk-forward consensus
# 1,108 of 1,575 against 1,103; see PLAN.md). Longer windows drift towards a
# season-long rating like Elo and Margin Rating.
GAMES = 12
# Predicted margin as a share of the difference in average recent margin, fitted to
# 2018-2026 results (0.737).
MARGIN_FACTOR = 0.74
# No form to go on, or level form: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@register
class FormEngine(Engine):
    name = "Form"
    default_weight = 6
    description = (
        "Tips the team with the better average margin over its last twelve games, across "
        "seasons. The margin is three-quarters of the difference between the two averages."
    )
    explanation = (
        ("Idea", "How a team is playing right now, win or lose."),
        (
            "Tips",
            f"Averages each team's margin over its last {GAMES} games, across seasons and "
            f"finals included, and tips the team with the better average.",
        ),
        (
            "Margin",
            f"{MARGIN_FACTOR:g} times the difference between the two averages.",
        ),
        ("Level", f"No games or level form go to the listed home team by {LEVEL_MARGIN:g}."),
    )

    def __init__(self, conn) -> None:
        super().__init__(conn)
        # team -> [(kickoff, margin from the team's point of view)], oldest first
        self._results: dict[int, list[tuple[int, int]]] | None = None

    def _load(self) -> dict[int, list[tuple[int, int]]]:
        results: dict[int, list[tuple[int, int]]] = {}
        for game in db.games_where(
            self.conn,
            "SELECT * FROM games WHERE complete = 100 AND hteam_id IS NOT NULL"
            " AND ateam_id IS NOT NULL ORDER BY start_unix, id",
        ):
            assert game.hteam_id is not None and game.ateam_id is not None  # the query's guarantee
            start, margin = int(game.start.timestamp()), game.hscore - game.ascore
            results.setdefault(game.hteam_id, []).append((start, margin))
            results.setdefault(game.ateam_id, []).append((start, -margin))
        return results

    def form(self, team_id: int, matchup: Matchup) -> float | None:
        """Average margin over the team's last GAMES games before `matchup` (None if none)."""
        if self._results is None:
            self._results = self._load()
        results = self._results.get(team_id, [])
        before = bisect_left(results, int(matchup.start.timestamp()), key=lambda r: r[0])
        recent = results[max(0, before - GAMES) : before]
        return sum(m for _, m in recent) / len(recent) if recent else None

    def predict(self, matchup: Matchup) -> Prediction:
        home = self.form(matchup.home_id, matchup) or 0.0
        away = self.form(matchup.away_id, matchup) or 0.0
        gap = home - away
        if abs(gap) < 1e-9:
            return Prediction(matchup.home_id, margin=LEVEL_MARGIN)
        winner = matchup.home_id if gap > 0 else matchup.away_id
        return Prediction(winner, margin=max(LEVEL_MARGIN, MARGIN_FACTOR * abs(gap)))
