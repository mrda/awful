# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime

import pytest
from conftest import load_fixture

from awful import db
from awful.engines import Matchup, engine_classes
from awful.engines.home_ground import HOME_GROUND_MARGIN, HomeGroundEngine
from awful.squiggle import Team
from awful.venues import _ZONE_NAMES, HOME_GROUNDS, is_home_ground

TEAMS = {
    t.name: t
    for t in (
        Team(1, "Adelaide", "ADE", 1991, 9999),
        Team(2, "Collingwood", "COL", 1897, 9999),
        Team(3, "Richmond", "RIC", 1908, 9999),
        Team(4, "Melbourne", "MEL", 1897, 9999),
        Team(5, "Sydney", "SYD", 1897, 9999),
        Team(6, "Hawthorn", "HAW", 1925, 9999),
        Team(7, "Tasmania", "TAS", 2028, 9999),  # no home grounds listed yet
    )
}


@pytest.fixture
def engine(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    db.upsert_teams(conn, TEAMS.values())
    yield HomeGroundEngine(conn)
    conn.close()


def tip(engine, home, away, venue):
    matchup = Matchup(
        2026, 5, TEAMS[home].id, TEAMS[away].id, venue, datetime(2026, 4, 1, tzinfo=UTC)
    )
    p = engine.predict(matchup)
    winner = next(name for name, t in TEAMS.items() if t.id == p.winner_id)
    return winner, p.margin


def test_engine_order():
    assert [c.name for c in engine_classes()] == [
        "Ladder",
        "Home Ground",
        "Streak",
        "Head to Head",
        "Break",
        "Travel",
        "Elo",
        "Margin Rating",
        "Form",
        "Percentage",
        "Ground Advantage",
        "Scoring Shots",
        "Tipping Odds",
    ]


def test_listed_home_team_at_home(engine):
    assert tip(engine, "Sydney", "Adelaide", "S.C.G.") == ("Sydney", HOME_GROUND_MARGIN)


def test_listed_away_team_at_home(engine):
    # e.g. a "home" game sold to a ground that is the opponent's home.
    assert tip(engine, "Melbourne", "Adelaide", "Adelaide Oval") == ("Adelaide", 8.0)


def test_shared_ground_halves_margin(engine):
    assert tip(engine, "Collingwood", "Richmond", "M.C.G.") == ("Collingwood", 4.0)
    assert tip(engine, "Richmond", "Collingwood", "M.C.G.") == ("Richmond", 4.0)


def test_neutral_ground_one_point(engine):
    assert tip(engine, "Adelaide", "Melbourne", "Marrara Oval") == ("Adelaide", 1.0)


def test_secondary_grounds_are_neutral(engine):
    # Traeger Park (Melbourne) and Marrara Oval (Gold Coast) don't count as home grounds.
    assert tip(engine, "Melbourne", "Adelaide", "Traeger Park") == ("Melbourne", 1.0)
    assert tip(engine, "Adelaide", "Melbourne", "Traeger Park") == ("Adelaide", 1.0)


@pytest.mark.parametrize(
    ("team", "home", "not_home"),
    [
        ("Collingwood", "M.C.G.", "Docklands"),
        ("Hawthorn", "M.C.G.", "Docklands"),
        ("Hawthorn", "M.C.G.", "York Park"),
        ("Melbourne", "M.C.G.", "Traeger Park"),
        ("Carlton", "Docklands", "M.C.G."),
        ("Essendon", "Docklands", "M.C.G."),
        ("North Melbourne", "Docklands", "Bellerive Oval"),
        ("Western Bulldogs", "Docklands", "Eureka Stadium"),
        ("Gold Coast", "Carrara", "Marrara Oval"),
        ("Greater Western Sydney", "Sydney Showground", "Manuka Oval"),
    ],
)
def test_home_ground_choices(team, home, not_home):
    assert is_home_ground(team, home)
    assert not is_home_ground(team, not_home)


def test_venue_aliases_count(engine):
    assert is_home_ground("Collingwood", "M.C.G.")
    assert is_home_ground("Western Bulldogs", "Marvel Stadium")


def test_team_without_home_grounds(engine):
    assert tip(engine, "Tasmania", "Sydney", "S.C.G.") == ("Sydney", 8.0)
    assert tip(engine, "Tasmania", "Adelaide", "York Park") == ("Tasmania", 1.0)


def test_every_current_team_has_home_grounds():
    names = {t["name"] for t in load_fixture("teams")["teams"]}
    assert names <= HOME_GROUNDS.keys()


def test_home_grounds_are_known_venues():
    assert set().union(*HOME_GROUNDS.values()) <= _ZONE_NAMES.keys()
