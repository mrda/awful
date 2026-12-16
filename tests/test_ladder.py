# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import math

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store
from conftest import load_fixture

from awful import db
from awful.ladder import ladder
from awful.squiggle import Game


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def by_team(entries):
    return {e.team_id: e for e in entries}


def test_points_and_percentage(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 100, 50),
            game(2026, 1, CATS, DOGS, 80, 80),
        ],
    )
    rows = by_team(ladder(conn, 2026))
    assert (rows[ANTS].wins, rows[ANTS].points, rows[ANTS].percentage) == (1, 4, 200.0)
    assert (rows[BEES].losses, rows[BEES].points, rows[BEES].percentage) == (1, 0, 50.0)
    assert (rows[CATS].draws, rows[CATS].points, rows[CATS].percentage) == (1, 2, 100.0)
    assert [e.team_id for e in ladder(conn, 2026)] == [ANTS, CATS, DOGS, BEES]


def test_percentage_breaks_ties(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 60, 50),
            game(2026, 1, CATS, DOGS, 120, 50),
        ],
    )
    assert [e.team_id for e in ladder(conn, 2026)][:2] == [CATS, ANTS]


def test_name_breaks_exact_ties(conn):
    store(conn, [game(2026, 1, BEES, ANTS, 50, 50), game(2026, 1, DOGS, CATS, 50, 50)])
    assert [e.team for e in ladder(conn, 2026)] == ["Ants", "Bees", "Cats", "Dogs"]


def test_predicted_games_count_as_tipped_without_scores(conn):
    played = game(2026, 1, ANTS, BEES, 90, 60)
    tipped = game(2026, 2, CATS, ANTS)  # not played; tipped to Ants by 12
    later = game(2026, 3, BEES, CATS)  # after the round asked for
    store(conn, [played, tipped, later])
    table = by_team(
        ladder(conn, 2026, 2, predicted={tipped.id: (ANTS, 12.0), later.id: (BEES, 5.0)})
    )
    assert (table[ANTS].played, table[ANTS].wins, table[ANTS].points) == (2, 2, 8)
    assert (table[CATS].played, table[CATS].losses) == (1, 1)
    assert (table[ANTS].points_for, table[ANTS].points_against) == (90, 60)  # played games only
    assert table[CATS].points_for == 0 and table[BEES].wins == 0  # round 3 isn't counted


def test_predicted_margin_breaks_ties_left_by_percentage(conn):
    one, two = game(2026, 1, ANTS, BEES), game(2026, 1, CATS, DOGS)
    store(conn, [one, two])
    entries = ladder(conn, 2026, 1, predicted={one.id: (ANTS, 3.0), two.id: (DOGS, 20.0)})
    assert [e.team_id for e in entries] == [DOGS, ANTS, BEES, CATS]


def test_through_round(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 100, 50),
            game(2026, 2, BEES, ANTS, 100, 50),
        ],
    )
    assert by_team(ladder(conn, 2026, through_round=1))[ANTS].played == 1
    assert by_team(ladder(conn, 2026))[ANTS].played == 2


def test_opening_round_counts(conn):
    store(conn, [game(2026, 0, ANTS, BEES, 100, 50)])
    assert by_team(ladder(conn, 2026, through_round=0))[ANTS].points == 4


def test_unplayed_and_finals_ignored_but_teams_listed(conn):
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES),  # fixture only
            game(2026, 1, CATS, DOGS, 90, 60),
            game(2026, 25, CATS, DOGS, 10, 100, is_final=2),
        ],
    )
    rows = by_team(ladder(conn, 2026))
    assert len(rows) == 4
    assert rows[ANTS].played == 0 and rows[ANTS].percentage == 0.0
    assert rows[CATS].wins == 1 and rows[CATS].played == 1


def test_percentage_with_nothing_conceded():
    from awful.ladder import LadderEntry

    assert LadderEntry(1, 1, "Ants", 1, 1, 0, 0, 50, 0).percentage == math.inf


def test_empty_season(conn):
    assert ladder(conn, 2030) == []


def test_real_2026_season_is_consistent(conn):
    games = [Game.from_api(g) for g in load_fixture("games_2026")["games"]]
    db.upsert_teams(conn, [])
    db.replace_season(conn, 2026, games)
    rows = ladder(conn, 2026)
    assert len(rows) == 18
    assert {e.played for e in rows} == {23}
    assert sum(e.wins for e in rows) == sum(e.losses for e in rows)
    assert sum(e.points_for for e in rows) == sum(e.points_against for e in rows)
    assert sum(e.draws for e in rows) == 6  # three drawn games
    assert [e.position for e in rows] == list(range(1, 19))


@pytest.mark.parametrize(
    ("standings", "through_round"),
    [("standings_2026", None), ("standings_2026_r10", 10)],
    ids=["final", "after-round-10"],
)
def test_matches_official_standings(conn, standings, through_round):
    games = [Game.from_api(g) for g in load_fixture("games_2026")["games"]]
    db.replace_season(conn, 2026, games)
    official = sorted(load_fixture(standings)["standings"], key=lambda s: s["rank"])
    ours = ladder(conn, 2026, through_round)
    assert [e.team_id for e in ours] == [s["id"] for s in official]
    for entry, s in zip(ours, official, strict=True):
        assert (entry.played, entry.wins, entry.losses, entry.draws) == (
            s["played"],
            s["wins"],
            s["losses"],
            s["draws"],
        )
        assert (entry.points_for, entry.points_against, entry.points) == (
            s["for"],
            s["against"],
            s["pts"],
        )
        assert entry.percentage == pytest.approx(s["percentage"])
