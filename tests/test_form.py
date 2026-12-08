# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store

from awful import db
from awful.engines import Matchup
from awful.engines import form as form_module
from awful.engines.form import FormEngine


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def matchup(year, rnd, home, away):
    return Matchup(year, rnd, home, away, "M.C.G.", game(year, rnd, home, away).start)


def test_no_form_tips_home_team_by_one(conn):
    store(conn, [game(2026, 1, ANTS, BEES)])
    engine = FormEngine(conn)
    assert engine.form(ANTS, matchup(2026, 1, ANTS, BEES)) is None
    p = engine.predict(matchup(2026, 1, BEES, ANTS))
    assert p.winner_id == BEES and p.margin == 1


def test_form_is_average_margin_of_recent_games_before_kickoff(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 100, 70),  # Ants +30
            game(2026, 2, CATS, ANTS, 80, 70),  # Ants -10
            game(2026, 3, ANTS, DOGS, 90, 50),  # Ants +40 (after the round-3 tip)
        ],
    )
    engine = FormEngine(conn)
    assert engine.form(ANTS, matchup(2026, 3, ANTS, DOGS)) == 10
    assert engine.form(BEES, matchup(2026, 3, ANTS, DOGS)) == -30


def test_only_the_last_few_games_count_across_seasons(conn, monkeypatch):
    monkeypatch.setattr(form_module, "GAMES", 2)
    store(
        conn,
        [
            game(2025, 1, ANTS, BEES, 200, 0),  # too old to count
            game(2025, 2, ANTS, BEES, 80, 70),  # +10, last season
            game(2026, 1, ANTS, BEES, 70, 80),  # -10
        ],
    )
    assert FormEngine(conn).form(ANTS, matchup(2026, 2, ANTS, BEES)) == 0


def test_better_form_tipped_by_share_of_the_gap(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 100, 60), game(2026, 2, BEES, ANTS)])
    p = FormEngine(conn).predict(matchup(2026, 2, BEES, ANTS))
    assert p.winner_id == ANTS
    assert p.margin == pytest.approx(form_module.MARGIN_FACTOR * 80)
