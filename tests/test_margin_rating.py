# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store

from awful import db
from awful.engines import Matchup
from awful.engines import margin_rating as mr
from awful.engines.margin_rating import MarginRatingEngine, _solve_linear


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def matchup(year, rnd, home, away, venue="M.C.G."):
    return Matchup(year, rnd, home, away, venue, game(year, rnd, home, away).start)


def test_solve_linear():
    assert _solve_linear([[2.0, 1.0], [1.0, 3.0]], [3.0, 5.0]) == pytest.approx([0.8, 1.4])


def test_no_results_tips_home_team_by_one(conn):
    store(conn, [game(2026, 1, ANTS, BEES)])
    p = MarginRatingEngine(conn).predict(matchup(2026, 1, BEES, ANTS))
    assert p.winner_id == BEES and p.margin == 1


def test_ratings_only_use_earlier_results(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 100, 40), game(2026, 2, ANTS, BEES)])
    engine = MarginRatingEngine(conn)
    assert engine.ratings(matchup(2026, 1, ANTS, BEES)) == {}
    after = engine.ratings(matchup(2026, 2, ANTS, BEES))
    # One 60-point win, pulled towards zero by PRIOR_GAMES games' worth of prior.
    assert after[ANTS] - after[BEES] == pytest.approx(120 / (2 + mr.PRIOR_GAMES))
    assert after[ANTS] == pytest.approx(-after[BEES])


def test_beating_a_strong_team_counts_for_more(conn):
    # Ants and Cats both beat Dogs by 10, but Cats also beat Bees, who beat Ants.
    store(
        conn,
        [
            game(2026, 1, ANTS, DOGS, 80, 70),
            game(2026, 1, CATS, BEES, 90, 50, day=1),
            game(2026, 2, BEES, ANTS, 90, 60),
            game(2026, 2, CATS, DOGS, 80, 70, day=1),
            game(2026, 3, ANTS, CATS),
        ],
    )
    p = known(MarginRatingEngine(conn).predict(matchup(2026, 3, ANTS, CATS)))
    assert p.winner_id == CATS and known(p.margin) > 1


def test_last_season_carries_over_shrunk(conn):
    store(conn, [game(2025, 1, ANTS, BEES, 100, 40), game(2026, 1, ANTS, BEES)])
    engine = MarginRatingEngine(conn)
    end_2025 = engine.ratings(matchup(2025, 20, ANTS, BEES))
    start_2026 = engine.ratings(matchup(2026, 1, ANTS, BEES))
    assert start_2026[ANTS] == pytest.approx(mr.CARRY_OVER * end_2025[ANTS])


def test_ground_advantage(conn):
    engine = MarginRatingEngine(conn)
    engine._names = {ANTS: "Adelaide", BEES: "Collingwood", CATS: "Richmond"}
    both = mr.HOME_GROUND_POINTS + mr.TRAVEL_POINTS
    assert engine.advantage(ANTS, BEES, "Adelaide Oval") == both
    assert engine.advantage(BEES, CATS, "M.C.G.") == 0
    assert engine.advantage(BEES, ANTS, "Adelaide Oval") == -both
