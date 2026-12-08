# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Canonical venue names.

Squiggle has used different names for the same ground over time (sponsor names and
naming inconsistencies). Map them to one name so per-ground records are complete.
"""

from zoneinfo import ZoneInfo

from awful.config import MELBOURNE

ALIASES: dict[str, str] = {
    "Marvel Stadium": "Docklands",
    "Optus Stadium": "Perth Stadium",
    "GMHBA Stadium": "Kardinia Park",
    "University of Tasmania Stadium": "York Park",
    "UNSW Canberra Oval": "Manuka Oval",
    "Mars Stadium": "Eureka Stadium",
    "Adelaide Arena at Jiangwan Stadium": "Jiangwan Stadium",
}


def canonical(name: str) -> str:
    return ALIASES.get(name, name)


# Time zone of each (canonical) ground, for showing local start times. Squiggle's own
# "tz" field is always Melbourne time, so it can't be used for this.
_ZONE_NAMES: dict[str, str] = {
    # Victoria
    "M.C.G.": "Australia/Melbourne",
    "Docklands": "Australia/Melbourne",
    "Kardinia Park": "Australia/Melbourne",
    "Eureka Stadium": "Australia/Melbourne",
    # South Australia
    "Adelaide Oval": "Australia/Adelaide",
    "Norwood Oval": "Australia/Adelaide",
    "Barossa Park": "Australia/Adelaide",
    "Adelaide Hills": "Australia/Adelaide",
    # Western Australia
    "Perth Stadium": "Australia/Perth",
    "Subiaco": "Australia/Perth",
    "Hands Oval": "Australia/Perth",
    # Queensland
    "Gabba": "Australia/Brisbane",
    "Carrara": "Australia/Brisbane",
    "Cazaly's Stadium": "Australia/Brisbane",
    "Riverway Stadium": "Australia/Brisbane",
    # New South Wales and the ACT
    "S.C.G.": "Australia/Sydney",
    "Sydney Showground": "Australia/Sydney",
    "Stadium Australia": "Australia/Sydney",
    "Manuka Oval": "Australia/Sydney",
    # Tasmania
    "York Park": "Australia/Hobart",
    "Bellerive Oval": "Australia/Hobart",
    # Northern Territory
    "Marrara Oval": "Australia/Darwin",
    "Traeger Park": "Australia/Darwin",
    # Overseas
    "Jiangwan Stadium": "Asia/Shanghai",
}


def zone(venue: str) -> ZoneInfo:
    """Local time zone for a ground; Melbourne if the ground isn't known."""
    name = _ZONE_NAMES.get(canonical(venue))
    return ZoneInfo(name) if name else MELBOURNE


# Each club's home grounds (canonical names), keyed by Squiggle team name. The MCG is
# home to Collingwood, Richmond, Melbourne and Hawthorn; Docklands to St Kilda, the
# Western Bulldogs, North Melbourne, Essendon and Carlton. Secondary grounds such as
# Marrara, Manuka, Traeger Park, Bellerive, Eureka and York Park deliberately don't count.
HOME_GROUNDS: dict[str, frozenset[str]] = {
    "Adelaide": frozenset({"Adelaide Oval"}),
    "Brisbane Lions": frozenset({"Gabba"}),
    "Carlton": frozenset({"Docklands"}),
    "Collingwood": frozenset({"M.C.G."}),
    "Essendon": frozenset({"Docklands"}),
    "Fremantle": frozenset({"Perth Stadium", "Subiaco"}),
    "Geelong": frozenset({"Kardinia Park"}),
    "Gold Coast": frozenset({"Carrara"}),
    "Greater Western Sydney": frozenset({"Sydney Showground"}),
    "Hawthorn": frozenset({"M.C.G."}),
    "Melbourne": frozenset({"M.C.G."}),
    "North Melbourne": frozenset({"Docklands"}),
    "Port Adelaide": frozenset({"Adelaide Oval"}),
    "Richmond": frozenset({"M.C.G."}),
    "St Kilda": frozenset({"Docklands"}),
    "Sydney": frozenset({"S.C.G."}),
    "West Coast": frozenset({"Perth Stadium", "Subiaco"}),
    "Western Bulldogs": frozenset({"Docklands"}),
}


def is_home_ground(team: str, venue: str) -> bool:
    """Whether `venue` is one of `team`'s regular home grounds (False for unknown teams)."""
    return canonical(venue) in HOME_GROUNDS.get(team, frozenset())


# Travel regions (SPEC R24). Grounds in a team's home region need no travel; any other
# ground does. Grounds not listed are travel for everyone.
GROUND_REGIONS: dict[str, str] = {
    "M.C.G.": "Victoria",
    "Docklands": "Victoria",
    "Kardinia Park": "Victoria",
    "Eureka Stadium": "Victoria",
    "Adelaide Oval": "South Australia",
    "Norwood Oval": "South Australia",
    "Barossa Park": "South Australia",
    "Adelaide Hills": "South Australia",
    "Perth Stadium": "Western Australia",
    "Subiaco": "Western Australia",
    "Hands Oval": "Western Australia",
    "Gabba": "South-east Queensland",
    "Carrara": "South-east Queensland",
    "S.C.G.": "Sydney",
    "Sydney Showground": "Sydney",
    "Stadium Australia": "Sydney",
    "Manuka Oval": "Canberra",
    "York Park": "Tasmania",
    "Bellerive Oval": "Tasmania",
    "Marrara Oval": "Northern Territory",
    "Traeger Park": "Northern Territory",
    "Cazaly's Stadium": "North Queensland",
    "Riverway Stadium": "North Queensland",
    "Jiangwan Stadium": "China",
}

TEAM_REGIONS: dict[str, str] = {
    "Adelaide": "South Australia",
    "Brisbane Lions": "South-east Queensland",
    "Carlton": "Victoria",
    "Collingwood": "Victoria",
    "Essendon": "Victoria",
    "Fremantle": "Western Australia",
    "Geelong": "Victoria",
    "Gold Coast": "South-east Queensland",
    "Greater Western Sydney": "Sydney",
    "Hawthorn": "Victoria",
    "Melbourne": "Victoria",
    "North Melbourne": "Victoria",
    "Port Adelaide": "South Australia",
    "Richmond": "Victoria",
    "St Kilda": "Victoria",
    "Sydney": "Sydney",
    "West Coast": "Western Australia",
    "Western Bulldogs": "Victoria",
}


def travels(team: str, venue: str) -> bool:
    """Whether `team` has to travel to play at `venue` (True if either is unknown)."""
    region = GROUND_REGIONS.get(canonical(venue))
    return region is None or region != TEAM_REGIONS.get(team)
