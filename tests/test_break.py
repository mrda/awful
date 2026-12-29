# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import dataclasses
from datetime import UTC, datetime, timedelta

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store

from awful import db
from awful.engines import Matchup, engine_classes
from awful.engines.brk import POINTS_PER_DAY, BreakEngine


def at(g, days):
    """`g` moved `days` after its scheduled start."""
    return dataclasses.replace(g, start=g.start + timedelta(days=days))


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def predict(conn, g):
    p = known(BreakEngine(conn).predict(Matchup.from_game(g)))
    return p.winner_id, p.margin


def test_registered_with_default_weight():
    cls = next(c for c in engine_classes() if c.name == "Break")
    assert cls.default_weight == 8


def test_first_game_of_season_counts_as_ten_days(conn):
    store(conn, [game(2025, 20, ANTS, BEES, 90, 80)])  # last season doesn't count
    g = game(2026, 1, BEES, ANTS)
    assert BreakEngine(conn).rest_days(ANTS, Matchup.from_game(g)) == 10
    assert BreakEngine(conn).predict(Matchup.from_game(g)) is None  # level: no tip


def test_more_rest_wins_by_a_little_per_day(conn):
    r1 = game(2026, 1, ANTS, BEES, 90, 80)  # Ants and Bees play
    r1b = at(game(2026, 1, CATS, DOGS, 70, 60), 2)  # Cats and Dogs two days later
    store(conn, [r1, r1b])
    # Round 2, a week after round 1: Ants 7 days' rest, Cats 5.
    g = game(2026, 2, CATS, ANTS)
    assert predict(conn, g) == (ANTS, 1)  # 2 days x 0.4, but never less than 1


def test_bye_counts_only_as_extra_days(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 90, 80),
            game(2026, 1, CATS, DOGS, 90, 80),
            game(2026, 2, CATS, DOGS, 90, 80),  # Ants and Bees have the bye
        ],
    )
    g = game(2026, 3, CATS, ANTS)  # Ants: 14 days, Cats: 7 days
    assert predict(conn, g) == (ANTS, pytest.approx(7 * POINTS_PER_DAY))


def test_both_off_byes_no_bonus(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 90, 80),
            at(game(2026, 1, CATS, DOGS, 90, 80), -1),
        ],
    )
    g = game(2026, 3, ANTS, CATS)  # Ants 14 days, Cats 15 days
    assert predict(conn, g) == (CATS, 1)


def test_equal_rest_gives_no_tip(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 90, 80)])
    # Round 2: Ants and Bees have each had 7 days' rest since round 1 (both teams, same break).
    assert BreakEngine(conn).predict(Matchup.from_game(game(2026, 2, BEES, ANTS))) is None


def test_ignores_games_at_or_after_kickoff(conn):
    g = game(2026, 2, ANTS, BEES, 90, 80)
    store(conn, [g])
    # Its own result isn't "last game": both teams count as a first game (10 days), so level.
    assert BreakEngine(conn).rest_days(ANTS, Matchup.from_game(g)) == 10


def test_no_tip_while_dates_are_placeholders(conn):
    noon = datetime(2026, 7, 6, 2, tzinfo=UTC)  # 12pm in Melbourne
    last = game(2026, 17, ANTS, BEES, 90, 80)
    placeholders = [
        dataclasses.replace(game(2026, 18, home, away), start=noon)
        for home, away in ((ANTS, CATS), (BEES, DOGS))
    ]
    store(conn, [last, *placeholders])
    matchup = Matchup.from_game(placeholders[0])
    assert BreakEngine(conn).rest_days(ANTS, matchup) != BreakEngine(conn).rest_days(CATS, matchup)
    assert BreakEngine(conn).predict(matchup) is None
