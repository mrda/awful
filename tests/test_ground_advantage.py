# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store

from awful import db
from awful.engines import Matchup, engine_classes
from awful.engines.ground_advantage import GroundAdvantageEngine


def predict(conn, home, away, venue="M.C.G.", year=2026, rnd=10):
    g = game(year, rnd, home, away, venue=venue)
    p = GroundAdvantageEngine(conn).predict(Matchup(year, rnd, home, away, g.venue, g.start))
    return p.winner_id, p.margin


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def test_registered_outside_the_consensus():
    cls = next(c for c in engine_classes() if c.name == "Ground Advantage")
    assert cls.default_weight == 0


def test_better_record_at_the_ground_is_tipped(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, CATS, 100, 50, venue="Gabba"),
            game(2026, 2, DOGS, ANTS, 100, 50, venue="Gabba"),
            game(2026, 3, ANTS, DOGS, 100, 50, venue="Gabba"),
            game(2026, 4, BEES, CATS, 50, 100, venue="Gabba"),
        ],
    )
    assert predict(conn, BEES, ANTS, venue="Gabba")[0] == ANTS


def test_only_this_grounds_record_counts(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, CATS, 100, 50, venue="Docklands"),
            game(2026, 2, ANTS, CATS, 100, 50, venue="Docklands"),
            game(2026, 3, BEES, CATS, 100, 50, venue="Gabba"),
        ],
    )
    assert predict(conn, ANTS, BEES, venue="Gabba")[0] == BEES


def test_small_samples_are_pulled_towards_even(conn):
    store(conn, [game(2026, 9, ANTS, CATS, 100, 50)])  # one win, a week ago
    rate = GroundAdvantageEngine(conn).win_rate(
        ANTS, Matchup(2026, 10, ANTS, BEES, "M.C.G.", game(2026, 10, ANTS, BEES).start)
    )
    assert rate == pytest.approx((1 + 2.5) / (1 + 5), abs=0.01)


def test_recent_games_count_more(conn):
    store(
        conn,
        [
            game(2021, 1, ANTS, CATS, 100, 50),
            game(2022, 1, ANTS, CATS, 100, 50),
            game(2026, 8, ANTS, CATS, 50, 100),
            game(2026, 1, BEES, CATS, 100, 90),
        ],
    )
    # Ants' two old wins weigh far less than their loss last fortnight.
    assert predict(conn, ANTS, BEES)[0] == BEES


def test_margin_scales_with_the_difference(conn):
    store(conn, [game(2026, 9, ANTS, CATS, 100, 50)])
    winner, margin = predict(conn, BEES, ANTS)
    rate = GroundAdvantageEngine(conn).win_rate(
        ANTS, Matchup(2026, 10, BEES, ANTS, "M.C.G.", game(2026, 10, BEES, ANTS).start)
    )
    assert winner == ANTS and margin == pytest.approx(0.9 * 100 * (rate - 0.5))


def test_draws_count_as_half_a_win(conn):
    store(conn, [game(2026, 9, ANTS, BEES, 80, 80)])
    assert predict(conn, BEES, ANTS) == (BEES, 1.0)


def test_no_history_goes_to_home_team(conn):
    store(conn, [game(2026, 1, CATS, DOGS, 90, 50, venue="Gabba")])
    assert predict(conn, BEES, ANTS) == (BEES, 1.0)


def test_ignores_games_on_or_after_kickoff(conn):
    g = game(2026, 10, ANTS, BEES, 100, 10)
    store(conn, [g])
    p = GroundAdvantageEngine(conn).predict(Matchup(2026, 10, BEES, ANTS, g.venue, g.start))
    assert (p.winner_id, p.margin) == (BEES, 1.0)


def test_uses_canonical_venue_names(conn):
    store(conn, [game(2026, 9, ANTS, CATS, 100, 50, venue="Marvel Stadium")])
    assert predict(conn, BEES, ANTS, venue="Docklands")[0] == ANTS
