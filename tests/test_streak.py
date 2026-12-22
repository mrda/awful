# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store

from awful import db
from awful.engines import Matchup
from awful.engines.streak import POINTS_PER_WIN, StreakEngine

KICKOFF = datetime(2026, 3, 1, tzinfo=UTC)


@pytest.fixture
def engine(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    store(
        conn,
        [
            game(2025, 1, ANTS, BEES, 100, 50),  # last season doesn't count
            game(2026, 1, ANTS, BEES, 90, 80),  # Ants W
            game(2026, 1, CATS, DOGS, 70, 70),  # draw
            game(2026, 2, ANTS, CATS, 80, 60),  # Ants W W
            game(2026, 2, BEES, DOGS, 90, 50),  # Bees L W
            game(2026, 3, ANTS, DOGS, 99, 10),  # Ants W W W
            game(2026, 3, BEES, CATS, 40, 50),  # Bees L W L; Cats D L W
            game(2026, 4, ANTS, BEES),
            game(2026, 4, CATS, DOGS),
        ],
    )
    yield StreakEngine(conn)
    conn.close()


def predict(engine, rnd, home, away):
    matchup = Matchup(2026, rnd, home, away, "M.C.G.", game(2026, rnd, home, away).start)
    p = engine.predict(matchup)
    return p.winner_id, p.margin


def test_scores_count_runs_of_wins_and_losses_before_the_round(engine):
    def score(team, rnd):
        return engine.score(team, Matchup(2026, rnd, team, team, "M.C.G.", KICKOFF))

    assert [score(ANTS, r) for r in (1, 2, 3, 4)] == [0, 1, 2, 3]
    assert score(BEES, 4) == -1  # lost round 3
    assert score(CATS, 2) == 0  # drew round 1
    assert score(CATS, 4) == 1
    assert [score(DOGS, r) for r in (2, 3, 4)] == [0, -1, -2]  # drew, then lost twice


def test_better_run_tipped_by_points_per_streak_point(engine):
    assert predict(engine, 4, BEES, ANTS) == (ANTS, pytest.approx(4 * POINTS_PER_WIN))
    assert predict(engine, 4, CATS, DOGS) == (CATS, pytest.approx(3 * POINTS_PER_WIN))


def test_level_streaks_go_to_home_team_by_one(engine):
    assert predict(engine, 1, BEES, ANTS) == (BEES, 1)  # nobody has played yet
    assert predict(engine, 2, DOGS, CATS) == (DOGS, 1)  # both on zero


def test_opening_round_has_no_streaks(engine):
    assert predict(engine, 0, DOGS, ANTS) == (DOGS, 1)
