# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Club colours for the team badges on the web front end (SPEC R32).

Colours only, never logos (which are trademarks). Keyed by Squiggle's team name.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Colours:
    background: str  # the badge's main colour
    text: str  # initials on top of the background; chosen for contrast
    accent: str  # a second club colour, used as the badge's ring


_CLUBS: dict[str, Colours] = {
    "Adelaide": Colours("#002B5C", "#FFD200", "#E21937"),
    "Brisbane Lions": Colours("#A30046", "#FDBE57", "#FDBE57"),
    "Carlton": Colours("#0E1E3F", "#FFFFFF", "#0E1E3F"),
    "Collingwood": Colours("#000000", "#FFFFFF", "#FFFFFF"),
    "Essendon": Colours("#CC2031", "#FFFFFF", "#000000"),
    "Fremantle": Colours("#2A0D45", "#FFFFFF", "#CBB67C"),
    "Geelong": Colours("#001E62", "#FFFFFF", "#FFFFFF"),
    "Gold Coast": Colours("#D7282E", "#FFCD00", "#FFCD00"),
    "Greater Western Sydney": Colours("#F15C22", "#FFFFFF", "#353D3F"),
    "Hawthorn": Colours("#4D2004", "#FBBF15", "#FBBF15"),
    "Melbourne": Colours("#0F1131", "#FFFFFF", "#CC2031"),
    "North Melbourne": Colours("#1B3F94", "#FFFFFF", "#FFFFFF"),
    "Port Adelaide": Colours("#000000", "#FFFFFF", "#008AAB"),
    "Richmond": Colours("#FFD200", "#000000", "#000000"),
    "St Kilda": Colours("#ED0F05", "#FFFFFF", "#000000"),
    "Sydney": Colours("#ED171F", "#FFFFFF", "#FFFFFF"),
    "West Coast": Colours("#003087", "#F2A900", "#F2A900"),
    "Western Bulldogs": Colours("#014896", "#FFFFFF", "#E21937"),
}

_UNKNOWN = Colours("#6B7280", "#FFFFFF", "#9CA3AF")


def colours(team_name: str) -> Colours:
    """The club's colours, or neutral grey for a team we don't know."""
    return _CLUBS.get(team_name, _UNKNOWN)
