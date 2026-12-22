# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import timedelta

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store

from awful import db
from awful.engines import Matchup, engine_classes
from awful.engines.head_to_head import HeadToHeadEngine


def predict(conn, home, away, year=2026, rnd=10):
    g = game(year, rnd, home, away)
    p = HeadToHeadEngine(conn).predict(Matchup(year, rnd, home, away, g.venue, g.start))
    return p.winner_id, p.margin


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def test_registered_with_default_weight():
    cls = next(c for c in engine_classes() if c.name == "Head to Head")
    assert cls.default_weight == 10


def test_more_wins_tipped_regardless_of_venue(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 100, 80),
            game(2026, 2, BEES, ANTS, 70, 90),  # Ants win away
        ],
    )
    assert predict(conn, BEES, ANTS)[0] == ANTS
    assert predict(conn, ANTS, BEES)[0] == ANTS


def test_recent_win_outweighs_older_wins(conn):
    store(
        conn,
        [
            game(2022, 1, ANTS, BEES, 100, 50),
            game(2023, 1, ANTS, BEES, 100, 50),
            game(2026, 5, BEES, ANTS, 80, 60),  # one recent Bees win
        ],
    )
    # Two wins from 3-4 years ago weigh about 0.2 together; last month's win weighs ~0.9.
    assert predict(conn, ANTS, BEES)[0] == BEES


def test_margin_is_half_weighted_average_margin(conn):
    store(conn, [game(2026, 9, ANTS, BEES, 100, 60)])  # a week before round 10
    winner, margin = predict(conn, ANTS, BEES)
    assert winner == ANTS and margin == pytest.approx(20, abs=0.2)


def test_margin_at_least_one_point(conn):
    # Ants won both recent meetings narrowly, but lost an older one by a lot.
    store(
        conn,
        [
            game(2025, 1, ANTS, BEES, 10, 150),
            game(2026, 8, ANTS, BEES, 61, 60),
            game(2026, 9, ANTS, BEES, 61, 60),
        ],
    )
    winner, margin = predict(conn, ANTS, BEES)
    assert winner == ANTS and known(margin) >= 1


def test_no_history_goes_to_home_team(conn):
    store(conn, [game(2026, 1, CATS, DOGS, 90, 50)])
    assert predict(conn, ANTS, BEES) == (ANTS, 1.0)


def test_even_record_goes_to_home_team(conn):
    store(conn, [game(2026, 9, ANTS, BEES, 80, 80)])  # a draw
    assert predict(conn, BEES, ANTS) == (BEES, 1.0)


def test_ignores_games_on_or_after_kickoff(conn):
    g = game(2026, 10, ANTS, BEES, 100, 10)
    store(conn, [g])
    p = HeadToHeadEngine(conn).predict(Matchup(2026, 10, BEES, ANTS, g.venue, g.start))
    assert (p.winner_id, p.margin) == (BEES, 1.0)
    later = Matchup(2026, 11, BEES, ANTS, g.venue, g.start + timedelta(days=7))
    assert HeadToHeadEngine(conn).predict(later).winner_id == ANTS
