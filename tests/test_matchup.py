# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from dataclasses import replace

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store

from awful import db
from awful.matchup import form
from awful.queries import Record


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def test_records_count_only_games_before_this_one(conn):
    this = game(2026, 5, ANTS, BEES, 50, 100, venue="Gabba")
    store(
        conn,
        [
            game(2025, 3, ANTS, BEES, 100, 50, venue="Gabba"),
            game(2025, 25, BEES, ANTS, 60, 60, venue="M.C.G.", is_final=1),  # finals count
            game(2026, 2, ANTS, CATS, 40, 90, venue="Gabba"),
            this,
            game(2026, 9, ANTS, BEES, 100, 50, venue="Gabba"),  # after: ignored
        ],
    )
    f = form(conn, this, ANTS)
    assert f.opponent_id == BEES
    assert f.against == Record(wins=1, draws=1)
    assert f.ground == Record(wins=1, losses=1)


def test_last_three_results_newest_first_across_seasons(conn):
    this = game(2026, 4, ANTS, BEES)
    store(
        conn,
        [
            game(2025, 20, CATS, ANTS, 70, 80),
            game(2026, 1, ANTS, DOGS, 90, 60),
            game(2026, 2, CATS, ANTS, 100, 50),
            game(2026, 3, ANTS, DOGS, 66, 66),
            this,
        ],
    )
    f = form(conn, this, ANTS)
    assert not f.season_only
    assert [
        (r.game.round, r.opponent_id, r.points_for, r.points_against, r.result) for r in f.recent
    ] == [
        (3, DOGS, 66, 66, "D"),
        (2, CATS, 50, 100, "L"),
        (1, DOGS, 90, 60, "W"),
    ]


def test_results_have_goals_and_behinds_from_the_teams_side(conn):
    # Cats 12.10 (82) beat Ants 10.8 (68) at home.
    played = replace(
        game(2026, 1, CATS, ANTS, 82, 68), hgoals=12, hbehinds=10, agoals=10, abehinds=8
    )
    unknown = game(2026, 2, ANTS, DOGS, 90, 60)
    this = game(2026, 3, ANTS, BEES)
    store(conn, [played, unknown, this])
    newer, older = form(conn, this, ANTS).recent
    assert (newer.shots_for, newer.shots_against) == (None, None)
    assert (older.shots_for, older.shots_against) == ((10, 8), (12, 10))


@pytest.mark.parametrize("rnd", [0, 1, 2])
def test_early_rounds_show_this_season_only(conn, rnd):
    this = game(2026, rnd, ANTS, BEES, day=1)
    store(conn, [game(2025, 20, ANTS, CATS, 80, 70), game(2026, 0, ANTS, DOGS, 90, 60), this])
    f = form(conn, this, ANTS)
    assert f.season_only
    assert all(r.game.year == 2026 for r in f.recent)


def test_ladder_is_as_it_stood_before_the_round(conn):
    this = game(2026, 3, BEES, ANTS)
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 100, 50),
            game(2026, 1, CATS, DOGS, 100, 50),
            game(2026, 2, BEES, CATS, 100, 90),
            game(2026, 2, DOGS, ANTS, 100, 40),
            this,
        ],
    )
    entry = known(form(conn, this, BEES).ladder)
    assert (entry.position, entry.wins, entry.losses, entry.played) == (
        4,
        1,
        1,
        2,
    )  # all 1-1; Bees have the lowest percentage


def test_no_ladder_before_the_teams_first_game(conn):
    this = game(2026, 1, ANTS, BEES)
    store(conn, [this, game(2026, 1, CATS, DOGS, 80, 60, day=-1)])
    assert form(conn, this, ANTS).ladder is None


def test_team_must_be_playing(conn):
    this = game(2026, 1, ANTS, BEES)
    store(conn, [this])
    with pytest.raises(ValueError):
        form(conn, this, CATS)


def test_last_three_meetings_newest_first_across_seasons(conn):
    this = game(2026, 1, ANTS, BEES)  # early rounds still show every season's meetings
    store(
        conn,
        [
            game(2023, 4, ANTS, BEES, 100, 50),
            game(2024, 4, BEES, ANTS, 80, 70),
            game(2025, 4, ANTS, BEES, 60, 60, venue="Gabba"),
            game(2025, 26, BEES, ANTS, 50, 90, is_final=1),
            game(2025, 5, ANTS, CATS, 100, 50),  # not a meeting
            this,
        ],
    )
    f = form(conn, this, ANTS)
    assert [(r.game.year, r.game.round, r.result) for r in f.meetings] == [
        (2025, 26, "W"),
        (2025, 4, "D"),
        (2024, 4, "L"),
    ]
    assert all(r.opponent_id == BEES for r in f.meetings)
    assert f.against == Record(wins=2, losses=1, draws=1)  # every meeting, not just 3
