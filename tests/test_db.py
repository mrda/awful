# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import dataclasses
import sqlite3

import pytest
from builders import known
from conftest import load_fixture

from awful import db
from awful.squiggle import Game, Team


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "nested" / "awful.db")
    yield conn
    conn.close()


def games(year: int) -> list[Game]:
    return [Game.from_api(g) for g in load_fixture(f"games_{year}")["games"]]


def test_connect_creates_schema(conn, tmp_path):
    assert (tmp_path / "nested" / "awful.db").exists()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert db.is_empty(conn)


def test_reconnect_keeps_data(tmp_path):
    path = tmp_path / "awful.db"
    with db.connect(path) as conn:
        db.replace_season(conn, 2026, games(2026))
    conn.close()
    conn = db.connect(path)
    assert len(db.season_games(conn, 2026)) == 218
    conn.close()


def test_games_round_trip(conn):
    original = games(2026)
    db.replace_season(conn, 2026, original)
    assert sorted(db.season_games(conn, 2026), key=lambda g: g.id) == sorted(
        original, key=lambda g: g.id
    )


def test_replace_season_updates_and_removes(conn):
    original = games(2027)
    db.replace_season(conn, 2027, original)
    changed = dataclasses.replace(original[0], venue="Somewhere New")
    db.replace_season(conn, 2027, [changed, *original[2:]])
    stored = {g.id: g for g in db.season_games(conn, 2027)}
    assert stored[changed.id].venue == "Somewhere New"
    assert original[1].id not in stored
    assert len(stored) == len(original) - 1


def test_replace_season_leaves_other_seasons(conn):
    db.replace_season(conn, 2026, games(2026))
    db.replace_season(conn, 2027, [])
    assert len(db.season_games(conn, 2026)) == 218


def test_replace_season_rejects_wrong_year(conn):
    with pytest.raises(ValueError):
        db.replace_season(conn, 2025, games(2026))


def test_is_season_complete(conn):
    db.replace_season(conn, 2026, games(2026))
    db.replace_season(conn, 2027, games(2027))
    assert db.is_season_complete(conn, 2026)
    assert not db.is_season_complete(conn, 2027)
    assert not db.is_season_complete(conn, 2020)


def test_teams_upsert(conn):
    db.upsert_teams(conn, [Team(1, "Adelaide", "ADE", 1991, 9999)])
    db.upsert_teams(conn, [Team(1, "Adelaide Crows", "ADE", 1991, 9999)])
    assert [t.name for t in db.teams(conn)] == ["Adelaide Crows"]


def test_venues_stored_canonically(conn):
    original = games(2026)
    renamed = [dataclasses.replace(original[0], venue="Marvel Stadium"), *original[1:]]
    db.replace_season(conn, 2026, renamed)
    assert db.season_games(conn, 2026)[0].venue == "Docklands"


def test_migration_canonicalises_existing_venues(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    db._MIGRATIONS[1](old)
    old.execute("PRAGMA user_version = 1")
    old.execute(
        "INSERT INTO games VALUES (1, 2019, 1, 'Round 1', 0, 0, 'Marvel Stadium',"
        " 1, 2, 0, 0, 0, NULL, '')"
    )
    old.commit()
    old.close()
    conn = db.connect(path)
    assert db.season_games(conn, 2019)[0].venue == "Docklands"
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    conn.close()


def test_engine_weights_round_trip(conn):
    assert db.engine_weights(conn) == {}
    db.set_engine_weights(conn, {"Ladder": 70.0, "Home Ground": 30.0})
    assert db.engine_weights(conn) == {"Ladder": 70.0, "Home Ground": 30.0}
    db.set_engine_weights(conn, {"Ladder": 100.0})
    assert db.engine_weights(conn) == {"Ladder": 100.0}
    db.clear_engine_weights(conn)
    assert db.engine_weights(conn) == {}


def test_engine_weights_persist(tmp_path):
    path = tmp_path / "w.db"
    conn = db.connect(path)
    db.set_engine_weights(conn, {"Ladder": 55.0, "Home Ground": 45.0})
    conn.close()
    conn = db.connect(path)
    assert db.engine_weights(conn) == {"Ladder": 55.0, "Home Ground": 45.0}
    conn.close()


def test_goals_and_behinds_round_trip(conn):
    db.replace_season(conn, 2026, games(2026))
    game = db.season_games(conn, 2026)[0]
    assert game.has_shots
    assert known(game.hgoals) * 6 + known(game.hbehinds) == game.hscore
    assert known(game.agoals) * 6 + known(game.abehinds) == game.ascore
    assert db.has_shots(conn, 2026)


def test_has_shots_false_for_seasons_stored_without_them(conn):
    db.replace_season(conn, 2026, [dataclasses.replace(g, hgoals=None) for g in games(2026)])
    assert not db.has_shots(conn, 2026)
    # Unplayed games have no goals or behinds yet, and don't count.
    unplayed = [dataclasses.replace(g, hgoals=None) for g in games(2027)]
    db.replace_season(conn, 2027, unplayed)
    assert db.has_shots(conn, 2027)


def test_migration_adds_goals_and_behinds(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    for version in range(1, 5):
        db._MIGRATIONS[version](old)
    old.execute("PRAGMA user_version = 4")
    old.execute(
        "INSERT INTO games VALUES (1, 2019, 1, 'Round 1', 0, 0, 'M.C.G.', 1, 2, 80, 70, 100, 1, '')"
    )
    old.commit()
    old.close()
    conn = db.connect(path)
    game = db.season_games(conn, 2019)[0]
    assert (game.hscore, game.hgoals, game.has_shots) == (80, None, False)
    assert not db.has_shots(conn, 2019)
    conn.close()


def test_a_failed_migration_leaves_the_database_as_it_was(tmp_path, monkeypatch):
    path = tmp_path / "awful.db"
    good = dict(db._MIGRATIONS)

    def fails_part_way(conn):
        db.run_script(conn, "ALTER TABLE games ADD COLUMN hgoals INTEGER; NOT SQL")

    monkeypatch.setitem(db._MIGRATIONS, 5, fails_part_way)
    with pytest.raises(sqlite3.OperationalError):
        db.connect(path)
    monkeypatch.setitem(db._MIGRATIONS, 5, good[5])
    conn = db.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert db.is_empty(conn)
    conn.close()


def test_best_tipping_has_every_season(conn):
    best = db.best_tipping(conn)
    assert list(best) == list(range(2017, 2027))
    assert (best[2017], best[2018], best[2025], best[2026]) == (76.0, 76.8, 79.7, 74.8)


def test_migration_adds_best_tipping_to_an_existing_database(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    for version in range(1, 6):
        db._MIGRATIONS[version](old)
    old.execute("INSERT INTO meta (key, value) VALUES ('last_sync', 'kept')")
    old.execute("PRAGMA user_version = 5")
    old.commit()
    old.close()

    conn = db.connect(path)
    assert len(db.best_tipping(conn)) == 10
    assert db.get_meta(conn, "last_sync") == "kept"
