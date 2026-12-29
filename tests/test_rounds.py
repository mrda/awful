# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import dataclasses
from datetime import UTC, datetime

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from conftest import load_fixture

from awful import db
from awful.rounds import (
    current_round_number,
    dates_unconfirmed,
    first_round_number,
    get_round,
    round_to_show,
)
from awful.squiggle import Game


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def at(year, month, day):
    return datetime(year, month, day, 12, tzinfo=UTC)


def test_mid_season_current_round(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 90, 80),
            game(2026, 1, CATS, DOGS, 70, 60),
            game(2026, 2, ANTS, CATS, 50, 40),
            game(2026, 2, BEES, DOGS),  # round 2 half played
            game(2026, 3, ANTS, DOGS),
        ],
    )
    rnd = known(round_to_show(conn, at(2026, 6, 1)))
    assert (rnd.year, rnd.number, rnd.off_season) == (2026, 2, False)
    assert len(rnd.games) == 2


def test_round_with_game_in_progress_is_current(conn):
    live = dataclasses.replace(game(2026, 1, CATS, DOGS, 30, 20), complete=50)
    store(conn, [game(2026, 1, ANTS, BEES, 90, 80), live, game(2026, 2, ANTS, CATS)])
    assert current_round_number(conn, 2026) == 1


def test_finals_do_not_count(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 90, 80),
            game(2026, 25, ANTS, BEES, is_final=2),  # unplayed final
            game(2027, 1, CATS, DOGS),
        ],
    )
    rnd = known(round_to_show(conn, at(2026, 9, 10)))
    assert (rnd.year, rnd.number, rnd.off_season) == (2027, 1, True)


def test_off_season_shows_opening_round_when_fixtured(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 90, 80),
            game(2027, 0, ANTS, BEES),
            game(2027, 1, CATS, DOGS),
        ],
    )
    rnd = known(round_to_show(conn, at(2026, 12, 1)))
    assert (rnd.year, rnd.number, rnd.off_season) == (2027, 0, True)


def test_off_season_without_next_fixture_shows_nothing(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 90, 80)])
    assert round_to_show(conn, at(2026, 12, 1)) is None


def test_new_year_before_season_is_round_one(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 90, 80), game(2027, 1, CATS, DOGS)])
    rnd = known(round_to_show(conn, at(2027, 1, 15)))
    assert (rnd.year, rnd.number, rnd.off_season) == (2027, 1, False)


def test_season_uses_melbourne_time(conn):
    store(conn, [game(2026, 1, ANTS, BEES, 90, 80), game(2027, 1, CATS, DOGS)])
    # 31 Dec 2026 14:00 UTC is already 1 Jan 2027 in Melbourne.
    rnd = known(round_to_show(conn, datetime(2026, 12, 31, 14, tzinfo=UTC)))
    assert rnd.off_season is False


def test_get_round_missing(conn):
    assert get_round(conn, 2026, 5) is None
    assert first_round_number(conn, 2030) is None


def test_real_off_season_shows_2027_round_one(conn):
    for year in (2026, 2027):
        db.replace_season(
            conn, year, [Game.from_api(g) for g in load_fixture(f"games_{year}")["games"]]
        )
    rnd = known(round_to_show(conn, at(2026, 12, 8)))
    assert (rnd.year, rnd.number, rnd.name, rnd.off_season) == (2027, 1, "Round 1", True)
    assert len(rnd.games) == 9
    assert [g.start for g in rnd.games] == sorted(g.start for g in rnd.games)


def test_placeholder_dates():
    # The bundled 2027 fixture: Squiggle has real times up to Round 16.
    games = [Game.from_api(g) for g in load_fixture("games_2027")["games"]]
    by_round = {n: [g for g in games if g.round == n and not g.is_final] for n in range(1, 25)}
    assert [n for n, r in by_round.items() if dates_unconfirmed(r)] == list(range(17, 25))
    assert not dates_unconfirmed(by_round[17][:1])  # one game alone may well be at noon
    started = [dataclasses.replace(by_round[17][0], complete=50), *by_round[17][1:]]
    assert not dates_unconfirmed(started)
