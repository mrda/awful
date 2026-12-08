# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Travel" engine: tip the team that hasn't had to travel (SPEC R24)."""

from __future__ import annotations

from datetime import timedelta

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register
from awful.venues import travels

# When only one team travels, the local team won 58.4% of 2018-2026 home-and-away games,
# by 7.9 points on average.
BASE_MARGIN = 8.0
# Extra margin per unit of difference in how often the teams travel: a local team that
# travels for 44% of its games facing a visitor that travels for 25% gets +3.8 points.
# (The data doesn't show this effect clearly; it's a deliberate design choice.)
EXPERIENCE_BONUS = 20.0
# How far back to look when measuring how often a team travels.
TRAVEL_HISTORY = timedelta(days=365)


@register
class TravelEngine(Engine):
    name = "Travel"
    default_weight = 9
    description = (
        "Tips the team that doesn't have to travel, by 8 points, plus more when the "
        "visitor rarely travels and the local team often does. Abstains when both teams "
        "are local or both are travelling."
    )
    explanation = (
        ("Idea", "Interstate trips are hard; staying home is an advantage."),
        (
            "Tips",
            "The team that doesn't have to travel. Each club has a home region (Victoria, "
            "South Australia, Western Australia, south-east Queensland or Sydney) and a "
            "team travels when the ground is outside it.",
        ),
        (
            "Margin",
            f"{BASE_MARGIN:g} points, plus up to {EXPERIENCE_BONUS:g} more when the local "
            f"team has travelled often in the past year and the visitor rarely has.",
        ),
        (
            "Abstains",
            "When both teams are local or both are travelling: it shows – and is left out "
            "of that game's consensus.",
        ),
        ("Tuned", "Travel advantage measured over 2018–2026."),
    )

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self._names = {t.id: t.name for t in db.teams(conn)}

    def _travels(self, team_id: int, venue: str) -> bool:
        return travels(self._names.get(team_id, ""), venue)

    def travel_rate(self, team_id: int, matchup: Matchup) -> float:
        """Share of the team's games in the past year played away from its home region."""
        games = db.games_where(
            self.conn,
            "SELECT * FROM games WHERE ? IN (hteam_id, ateam_id) AND complete = 100"
            " AND start_unix >= ? AND start_unix < ?",
            (
                team_id,
                int((matchup.start - TRAVEL_HISTORY).timestamp()),
                int(matchup.start.timestamp()),
            ),
        )
        if not games:
            return 0.0
        return sum(self._travels(team_id, g.venue) for g in games) / len(games)

    def predict(self, matchup: Matchup) -> Prediction | None:
        home_travels = self._travels(matchup.home_id, matchup.venue)
        away_travels = self._travels(matchup.away_id, matchup.venue)
        if home_travels == away_travels:
            return None  # both local or both travelling: favour neither
        local, visitor = (
            (matchup.away_id, matchup.home_id)
            if home_travels
            else (matchup.home_id, matchup.away_id)
        )
        experience = self.travel_rate(local, matchup) - self.travel_rate(visitor, matchup)
        return Prediction(local, margin=BASE_MARGIN + EXPERIENCE_BONUS * max(0.0, experience))
