# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime

import pytest
from conftest import load_fixture

from awful.config import MELBOURNE
from awful.venues import _ZONE_NAMES, ALIASES, canonical, zone


@pytest.mark.parametrize("year", [2026, 2027])
def test_every_fixture_venue_has_a_zone(year):
    venues = {canonical(g["venue"]) for g in load_fixture(f"games_{year}")["games"]}
    assert venues - _ZONE_NAMES.keys() == set()


def test_aliases_point_at_known_grounds():
    assert set(ALIASES.values()) <= _ZONE_NAMES.keys()


@pytest.mark.parametrize(
    ("venue", "abbrev"),
    [
        ("M.C.G.", "AEST"),
        ("Marvel Stadium", "AEST"),
        ("Adelaide Oval", "ACST"),
        ("Perth Stadium", "AWST"),
        ("Gabba", "AEST"),
        ("Marrara Oval", "ACST"),
        ("York Park", "AEST"),
    ],
)
def test_zone_abbreviations_in_winter(venue, abbrev):
    assert datetime(2026, 6, 1, tzinfo=UTC).astimezone(zone(venue)).tzname() == abbrev


def test_queensland_has_no_daylight_saving():
    march = datetime(2026, 3, 7, tzinfo=UTC)
    assert march.astimezone(zone("Gabba")).tzname() == "AEST"
    assert march.astimezone(zone("M.C.G.")).tzname() == "AEDT"


def test_unknown_venue_falls_back_to_melbourne():
    assert zone("Somewhere New") is MELBOURNE
