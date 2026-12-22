# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store

from awful import db
from awful.engines import Matchup
from awful.engines import elo as elo_module
from awful.engines.elo import AVERAGE, EloEngine


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def matchup(year, rnd, home, away, venue="M.C.G."):
    return Matchup(year, rnd, home, away, venue, game(year, rnd, home, away).start)


def test_everyone_starts_level_and_home_team_gets_the_tip(conn):
    store(conn, [game(2026, 1, ANTS, BEES)])
    engine = EloEngine(conn)
    assert engine.rating(ANTS, matchup(2026, 1, ANTS, BEES)) == AVERAGE
    p = engine.predict(matchup(2026, 1, BEES, ANTS))
    assert p.winner_id == BEES and p.margin == 1 and p.confidence == 0.5


def test_ratings_only_use_earlier_results(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 100, 40), game(2026, 2, BEES, ANTS, 30, 90)])
    engine = EloEngine(conn)
    r1, r2, r3 = (engine.rating(ANTS, matchup(2026, r, ANTS, BEES)) for r in (1, 2, 3))
    assert r1 == AVERAGE < r2 < r3
    # Ratings are zero-sum: what Ants gain, Bees lose.
    assert engine.rating(BEES, matchup(2026, 3, ANTS, BEES)) == pytest.approx(2 * AVERAGE - r3)


def test_bigger_wins_move_ratings_more(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 80, 70), game(2026, 1, CATS, DOGS, 120, 30, day=1)])
    engine = EloEngine(conn)
    after = matchup(2026, 2, ANTS, CATS)
    assert AVERAGE < engine.rating(ANTS, after) < engine.rating(CATS, after)


def test_draw_between_equals_changes_nothing(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 70, 70)])
    assert EloEngine(conn).rating(ANTS, matchup(2026, 2, ANTS, BEES)) == pytest.approx(AVERAGE)


def test_tips_higher_rating_with_margin_and_confidence(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 120, 40), game(2026, 2, BEES, ANTS)])
    p = known(EloEngine(conn).predict(matchup(2026, 2, BEES, ANTS)))
    assert p.winner_id == ANTS and known(p.margin) > 1 and 0.5 < known(p.confidence) < 1


def test_ratings_regress_towards_average_between_seasons(conn):
    store(conn, [game(2025, 1, ANTS, BEES, 120, 40), game(2026, 1, ANTS, BEES)])
    engine = EloEngine(conn)
    end_of_2025 = engine.rating(ANTS, matchup(2025, 20, ANTS, BEES))
    start_of_2026 = engine.rating(ANTS, matchup(2026, 1, ANTS, BEES))
    expected = AVERAGE + (end_of_2025 - AVERAGE) * (1 - elo_module.SEASON_REGRESSION)
    assert start_of_2026 == pytest.approx(expected)


def test_ground_advantage(conn, monkeypatch):
    engine = EloEngine(conn)
    engine._names = {ANTS: "Adelaide", BEES: "Collingwood", CATS: "Richmond"}
    hg, tr = elo_module.HOME_GROUND_BONUS, elo_module.TRAVEL_BONUS
    assert engine._advantage(ANTS, BEES, "Adelaide Oval") == hg + tr  # at home, visitor flew in
    assert engine._advantage(BEES, CATS, "M.C.G.") == 0  # shared ground
    assert engine._advantage(BEES, ANTS, "Adelaide Oval") == -(hg + tr)  # Adelaide's ground
