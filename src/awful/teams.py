# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Club colours for the team badges on the web front end (SPEC R32).

Colours only, never logos (which are trademarks). Keyed by Squiggle's team name.
"""

from __future__ import annotations

# A badge is a circle of vertical stripes in the club's main colours, left to right.
_CLUBS: dict[str, tuple[str, ...]] = {
    "Adelaide": ("#002B5C", "#E21937", "#FFD200"),
    "Brisbane Lions": ("#A30046", "#FDBE57", "#0054A6"),
    "Carlton": ("#0E1E3F", "#FFFFFF", "#0E1E3F"),
    "Collingwood": ("#000000", "#FFFFFF", "#000000", "#FFFFFF"),
    "Essendon": ("#CC2031", "#000000", "#CC2031"),
    "Fremantle": ("#2A0D45", "#CBB67C", "#2A0D45"),
    "Geelong": ("#001E62", "#FFFFFF", "#001E62", "#FFFFFF"),
    "Gold Coast": ("#D7282E", "#FFCD00", "#D7282E", "#FFCD00"),
    "Greater Western Sydney": ("#F15C22", "#FFFFFF", "#353D3F"),
    "Hawthorn": ("#4D2004", "#FBBF15", "#4D2004", "#FBBF15"),
    "Melbourne": ("#0F1131", "#CC2031", "#0F1131"),
    "North Melbourne": ("#1B3F94", "#FFFFFF", "#1B3F94", "#FFFFFF"),
    "Port Adelaide": ("#000000", "#FFFFFF", "#008AAB"),
    "Richmond": ("#FFD200", "#000000", "#FFD200", "#000000"),
    "St Kilda": ("#ED0F05", "#FFFFFF", "#000000"),
    "Sydney": ("#ED171F", "#FFFFFF", "#ED171F", "#FFFFFF"),
    "West Coast": ("#003087", "#F2A900", "#003087"),
    "Western Bulldogs": ("#014896", "#E21937", "#FFFFFF"),
}

_UNKNOWN = ("#6B7280", "#9CA3AF")


def colours(team_name: str) -> tuple[str, ...]:
    """The club's stripe colours, or neutral grey for a team we don't know."""
    return _CLUBS.get(team_name, _UNKNOWN)
