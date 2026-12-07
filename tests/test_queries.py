# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store

from awful import db
from awful.queries import Record, Streak, head_to_head, ladder_positions, streak, venue_record


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    store(
        conn,
        [
            # 2025
            game(2025, 1, ANTS, BEES, 100, 50, venue="Docklands"),
            game(2025, 2, BEES, ANTS, 70, 70, venue="Adelaide Oval"),
            game(2025, 26, ANTS, BEES, 40, 90, venue="M.C.G.", is_final=2),
            # 2026
            game(2026, 1, ANTS, CATS, 60, 90),
            game(2026, 2, DOGS, ANTS, 50, 80, venue="Marvel Stadium"),
            game(2026, 3, ANTS, BEES, 99, 60),
            game(2026, 4, BEES, ANTS, 100, 40),
            game(2026, 5, ANTS, DOGS),  # unplayed
        ],
    )
    yield conn
    conn.close()


def test_ladder_positions(conn):
    assert ladder_positions(conn, 2026, ANTS, CATS, through_round=1) == {CATS: 1, ANTS: 2}
    assert ladder_positions(conn, 2026, ANTS, 99) == {ANTS: 1, 99: None}


def test_head_to_head_includes_finals_and_both_venues(conn):
    assert head_to_head(conn, ANTS, BEES) == Record(wins=2, losses=2, draws=1)
    assert head_to_head(conn, BEES, ANTS) == Record(wins=2, losses=2, draws=1)


def test_head_to_head_before_cutoff(conn):
    assert head_to_head(conn, ANTS, BEES, before=datetime(2026, 1, 1, tzinfo=UTC)) == Record(
        wins=1, losses=1, draws=1
    )


def test_head_to_head_no_games(conn):
    record = head_to_head(conn, CATS, DOGS)
    assert record == Record() and record.win_rate is None


def test_venue_record_uses_canonical_names(conn):
    # Docklands (2025) and Marvel Stadium (2026) are the same ground.
    assert venue_record(conn, ANTS, "Docklands") == Record(wins=2)
    assert venue_record(conn, ANTS, "Marvel Stadium") == Record(wins=2)


def test_venue_record_before_cutoff(conn):
    assert venue_record(conn, ANTS, "Docklands", before=datetime(2026, 1, 1, tzinfo=UTC)) == (
        Record(wins=1)
    )


def test_streak(conn):
    assert streak(conn, ANTS, 2026) == Streak("L", 1)
    assert streak(conn, ANTS, 2026, through_round=3) == Streak("W", 2)
    assert streak(conn, ANTS, 2026, through_round=1) == Streak("L", 1)
    assert streak(conn, ANTS, 2026, through_round=0) is None


def test_streak_with_draw(conn):
    assert streak(conn, ANTS, 2025, through_round=2) == Streak("D", 1)


def test_win_rate_counts_draws_as_half():
    assert Record(wins=1, losses=1, draws=2).win_rate == 0.5
