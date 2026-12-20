# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import dataclasses

import pytest
from builders import ANTS, BEES, game, store

from awful import db
from awful.engines import Matchup
from awful.engines import scoring_shots as ss
from awful.engines.margin_rating import MarginRatingEngine
from awful.engines.scoring_shots import ScoringShotsEngine


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def matchup(year, rnd, home, away, venue="M.C.G."):
    return Matchup(year, rnd, home, away, venue, game(year, rnd, home, away).start)


def shots(g, hgoals, hbehinds, agoals, abehinds):
    """`g` with these goals and behinds (and the scores they make)."""
    return dataclasses.replace(
        g,
        hgoals=hgoals,
        hbehinds=hbehinds,
        agoals=agoals,
        abehinds=abehinds,
        hscore=6 * hgoals + hbehinds,
        ascore=6 * agoals + abehinds,
    )


def test_margin_blends_points_and_shots(conn):
    engine = ScoringShotsEngine(conn)
    # 14.6 (90) v 10.10 (70): a 20-point win from level scoring shots.
    level = shots(game(2026, 1, ANTS, BEES, 1, 0), 14, 6, 10, 10)
    assert engine.margin(level) == pytest.approx((1 - ss.SHOTS_SHARE) * 20)
    # 10.20 (80) v 12.2 (74): six points ahead, and ten more shots.
    wasteful = shots(game(2026, 1, ANTS, BEES, 1, 0), 10, 20, 12, 2)
    expected = ss.SHOTS_SHARE * ss.POINTS_PER_SHOT * 16 + (1 - ss.SHOTS_SHARE) * 6
    assert engine.margin(wasteful) == pytest.approx(expected)


def test_margin_without_goals_and_behinds_is_the_real_margin(conn):
    assert ScoringShotsEngine(conn).margin(game(2026, 1, ANTS, BEES, 90, 70)) == 20


def test_rates_on_shots_not_kicking_luck(conn):
    # Bees win on the scoreboard, but Ants had far more shots: Scoring Shots backs Ants.
    store(conn, [shots(game(2026, 1, ANTS, BEES, 1, 0), 8, 22, 12, 4), game(2026, 2, ANTS, BEES)])
    p = ScoringShotsEngine(conn).predict(matchup(2026, 2, BEES, ANTS, venue="Docklands"))
    assert p.winner_id == ANTS
    p = MarginRatingEngine(conn).predict(matchup(2026, 2, BEES, ANTS, venue="Docklands"))
    assert p.winner_id == BEES


def test_own_prior_and_carry_over(conn):
    store(conn, [game(2025, 1, ANTS, BEES, 100, 40), game(2026, 1, ANTS, BEES)])
    engine = ScoringShotsEngine(conn)
    end_2025 = engine.ratings(matchup(2025, 20, ANTS, BEES))
    assert end_2025[ANTS] - end_2025[BEES] == pytest.approx(120 / (2 + ss.PRIOR_GAMES))
    start_2026 = engine.ratings(matchup(2026, 1, ANTS, BEES))
    assert start_2026[ANTS] == pytest.approx(ss.CARRY_OVER * end_2025[ANTS])


def test_kept_out_of_the_consensus_by_default():
    assert ScoringShotsEngine.default_weight == 0
