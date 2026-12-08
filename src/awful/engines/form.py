# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Form" engine: tip the team with the better recent margins (SPEC R28)."""

from __future__ import annotations

from bisect import bisect_left

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register

# How many of a team's most recent games count, across seasons and finals included.
# Longer windows tip slightly better (12 games: 66.4%, against 65.5% for 8) but become
# a season-long rating like Elo and Margin Rating; 8 keeps this about current form.
GAMES = 8
# Predicted margin as a share of the difference in average recent margin, fitted to
# 2018-2026 results (0.66).
MARGIN_FACTOR = 0.66
# No form to go on, or level form: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


@register
class FormEngine(Engine):
    name = "Form"
    default_weight = 6
    description = (
        "Tips the team with the better average margin over its last eight games, across "
        "seasons. The margin is two-thirds of the difference between the two averages."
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
        (
            "Tuned",
            "Longer windows tip slightly better but turn into a season-long rating; "
            f"{GAMES} games keeps it about current form. Margin fitted to 2018–2026.",
        ),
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
