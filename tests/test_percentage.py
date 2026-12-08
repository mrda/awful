# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import pytest
from builders import ANTS, BEES, CATS, game, store

from awful import db
from awful.engines import Matchup
from awful.engines import percentage as pct
from awful.engines.percentage import PercentageEngine


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def matchup(year, rnd, home, away):
    return Matchup(year, rnd, home, away, "M.C.G.", game(year, rnd, home, away).start)


def test_nothing_to_go_on_tips_home_team_by_one(conn):
    store(conn, [game(2026, 1, ANTS, BEES)])
    engine = PercentageEngine(conn)
    assert engine.percentage(ANTS, matchup(2026, 1, ANTS, BEES)) is None
    p = engine.predict(matchup(2026, 1, BEES, ANTS))
    assert p.winner_id == BEES and p.margin == 1


def test_percentage_uses_home_and_away_games_before_kickoff(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 100, 50),
            game(2026, 2, CATS, ANTS, 100, 50),
            game(2026, 3, ANTS, BEES, 200, 0),  # after the round-3 tip
            game(2026, 30, ANTS, CATS, 0, 200, is_final=1),  # finals don't count
        ],
    )
    engine = PercentageEngine(conn)
    assert engine.percentage(ANTS, matchup(2026, 3, ANTS, BEES)) == pytest.approx(100)
    assert engine.percentage(BEES, matchup(2026, 3, ANTS, BEES)) == pytest.approx(50)


def test_last_season_counts_as_prior_games(conn):
    store(conn, [game(2025, 1, ANTS, BEES, 120, 80), game(2026, 1, ANTS, BEES, 60, 60)])
    engine = PercentageEngine(conn)
    # Start of 2026: last season alone, 120 for, 80 against.
    assert engine.percentage(ANTS, matchup(2026, 1, ANTS, BEES)) == pytest.approx(150)
    # After a 60-60 draw: (60 + 8 x 120) / (60 + 8 x 80).
    expected = 100 * (60 + pct.PRIOR_GAMES * 120) / (60 + pct.PRIOR_GAMES * 80)
    assert engine.percentage(ANTS, matchup(2026, 2, ANTS, BEES)) == pytest.approx(expected)


def test_better_percentage_tipped_by_points_per_percent(conn):
    store(conn, [game(2025, 1, ANTS, BEES, 120, 80), game(2026, 1, BEES, ANTS)])
    p = PercentageEngine(conn).predict(matchup(2026, 1, BEES, ANTS))
    gap = 150 - 100 * 80 / 120
    assert p.winner_id == ANTS and p.margin == pytest.approx(pct.POINTS_PER_PERCENT * gap)
