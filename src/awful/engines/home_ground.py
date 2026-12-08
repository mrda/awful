# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Home Ground" engine: tip the team playing at its home ground (SPEC R19)."""

from __future__ import annotations

from awful import db
from awful.engines.base import Engine, Matchup, Prediction, register
from awful.venues import is_home_ground

# Predicted margin when only one team is at home. In 2017-2026 home-and-away games,
# that team won by 7.8 points on average (median 7).
HOME_GROUND_MARGIN = 8.0
# Neither team at home: tip the listed home team by the smallest possible margin.
NEUTRAL_MARGIN = 1.0


@register
class HomeGroundEngine(Engine):
    name = "Home Ground"
    default_weight = 10
    description = (
        "Tips the team playing at its home ground, by 8 points. If the ground is home to "
        "both teams, tips the listed home team by half that; if it's home to neither, "
        "the listed home team by 1 point."
    )
    explanation = (
        ("Idea", "Teams play better at their own ground."),
        (
            "Tips",
            "The team playing at one of its regular home grounds: the MCG for Collingwood, "
            "Richmond, Melbourne and Hawthorn, Docklands for Carlton, Essendon, North "
            "Melbourne, St Kilda and the Western Bulldogs, and each other club's main "
            "ground. Secondary grounds such as Marrara, Manuka or York Park don't count.",
        ),
        (
            "Margin",
            f"{HOME_GROUND_MARGIN:g} points, the average home-ground advantage. If the "
            f"ground is home to both teams, the listed home team by "
            f"{HOME_GROUND_MARGIN / 2:g}; if it's home to neither, the listed home team by "
            f"{NEUTRAL_MARGIN:g}.",
        ),
        ("Tuned", "Home advantage measured over 2017–2026."),
    )

    def __init__(self, conn) -> None:
        super().__init__(conn)
        self._names = {t.id: t.name for t in db.teams(conn)}

    def _at_home(self, team_id: int, venue: str) -> bool:
        name = self._names.get(team_id)
        return name is not None and is_home_ground(name, venue)

    def predict(self, matchup: Matchup) -> Prediction:
        home = self._at_home(matchup.home_id, matchup.venue)
        away = self._at_home(matchup.away_id, matchup.venue)
        if home and away:  # a shared ground, e.g. Collingwood v Richmond at the M.C.G.
            return Prediction(matchup.home_id, margin=HOME_GROUND_MARGIN / 2)
        if home or away:
            winner = matchup.home_id if home else matchup.away_id
            return Prediction(winner, margin=HOME_GROUND_MARGIN)
        return Prediction(matchup.home_id, margin=NEUTRAL_MARGIN)  # e.g. a game in Darwin
