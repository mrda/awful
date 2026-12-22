# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime, timedelta

import pytest
from builders import known
from conftest import load_fixture

from awful import db
from awful.engines import Matchup, engine_classes, load_engines, predict_games
from awful.engines.travel import BASE_MARGIN, EXPERIENCE_BONUS, TravelEngine
from awful.squiggle import Game, Team
from awful.venues import _ZONE_NAMES, GROUND_REGIONS, TEAM_REGIONS, travels

TEAMS = {
    t.name: t
    for t in (
        Team(1, "Adelaide", "ADE", 1991, 9999),
        Team(2, "Collingwood", "COL", 1897, 9999),
        Team(3, "North Melbourne", "NOR", 1925, 9999),
        Team(4, "Essendon", "ESS", 1897, 9999),
        Team(5, "Sydney", "SYD", 1897, 9999),
        Team(6, "West Coast", "WCE", 1987, 9999),
        Team(7, "Geelong", "GEE", 1897, 9999),
    )
}
KICKOFF = datetime(2026, 6, 1, tzinfo=UTC)
_ids = iter(range(1, 10**6))


def past_game(home, away, venue, days_ago):
    return Game(
        id=next(_ids),
        year=2026,
        round=1,
        roundname="Round 1",
        is_final=0,
        start=KICKOFF - timedelta(days=days_ago),
        venue=venue,
        hteam_id=TEAMS[home].id,
        ateam_id=TEAMS[away].id,
        hscore=80,
        ascore=70,
        complete=100,
        winner_id=TEAMS[home].id,
        updated="",
    )


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    db.upsert_teams(conn, TEAMS.values())
    yield conn
    conn.close()


def predict(conn, home, away, venue):
    m = Matchup(2026, 10, TEAMS[home].id, TEAMS[away].id, venue, KICKOFF)
    p = TravelEngine(conn).predict(m)
    if p is None:
        return None
    return next(n for n, t in TEAMS.items() if t.id == p.winner_id), p.margin


def test_registered_with_default_weight():
    cls = next(c for c in engine_classes() if c.name == "Travel")
    assert cls.default_weight == 9


def test_local_team_tipped(conn):
    assert known(predict(conn, "Adelaide", "Collingwood", "Adelaide Oval"))[0] == "Adelaide"
    assert known(predict(conn, "Collingwood", "Adelaide", "Adelaide Oval"))[0] == "Adelaide"


def test_both_local_abstains(conn):
    assert predict(conn, "North Melbourne", "Essendon", "Docklands") is None
    assert predict(conn, "Geelong", "Collingwood", "M.C.G.") is None  # Geelong is Victorian


def test_both_travelling_abstains(conn):
    assert predict(conn, "Sydney", "West Coast", "Marrara Oval") is None


def test_base_margin_without_history(conn):
    assert predict(conn, "Adelaide", "Collingwood", "Adelaide Oval") == ("Adelaide", BASE_MARGIN)


def test_margin_grows_when_visitor_rarely_travels(conn):
    db.replace_season(
        conn,
        2026,
        [
            # Adelaide: 1 of 2 recent games away from SA. Collingwood: 0 of 2 away from Victoria.
            past_game("Adelaide", "Sydney", "Adelaide Oval", 7),
            past_game("Sydney", "Adelaide", "S.C.G.", 14),
            past_game("Collingwood", "Essendon", "M.C.G.", 7),
            past_game("Essendon", "Collingwood", "Docklands", 14),
            past_game("Collingwood", "Essendon", "M.C.G.", 400),  # over a year ago: ignored
        ],
    )
    winner, margin = known(predict(conn, "Adelaide", "Collingwood", "Adelaide Oval"))
    assert winner == "Adelaide"
    assert margin == pytest.approx(BASE_MARGIN + EXPERIENCE_BONUS * 0.5)


def test_margin_never_reduced_below_base(conn):
    db.replace_season(
        conn,
        2026,
        [
            past_game("Sydney", "West Coast", "S.C.G.", 7),  # West Coast travelled
            past_game("Collingwood", "Essendon", "M.C.G.", 7),  # Collingwood didn't
        ],
    )
    assert predict(conn, "Collingwood", "West Coast", "M.C.G.") == ("Collingwood", BASE_MARGIN)


def test_abstentions_left_out_of_predictions(conn):
    g = past_game("North Melbourne", "Essendon", "Docklands", -7)  # next week, both local
    tips = predict_games(load_engines(conn), [g])
    assert "Travel" not in tips[g.id]
    assert "Ladder" in tips[g.id]


def test_regions():
    assert not travels("Gold Coast", "Gabba")  # same region
    assert travels("Greater Western Sydney", "Manuka Oval")
    assert travels("Collingwood", "Somewhere New")
    assert travels("Tasmania", "York Park")  # unknown team


def test_every_current_team_and_known_ground_has_a_region():
    names = {t["name"] for t in load_fixture("teams")["teams"]}
    assert names <= TEAM_REGIONS.keys()
    assert GROUND_REGIONS.keys() == _ZONE_NAMES.keys()
