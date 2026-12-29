# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import load_fixture, requested_years, squiggle_transport

from awful import db
from awful.squiggle import SquiggleClient
from awful.sync import sync

OFF_SEASON = datetime(2026, 12, 8, tzinfo=UTC)  # 2026 complete, 2027 fixture out
MID_SEASON = datetime(2026, 6, 1, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def run(conn, now, requests=None, overrides=None):
    transport = squiggle_transport(requests, overrides)
    with SquiggleClient(transport=transport) as client:
        return sync(conn, client, now=now)


def mid_season_2026() -> dict:
    """The 2026 fixture as it looked on MID_SEASON: later games unplayed."""
    data = load_fixture("games_2026")
    cutoff = MID_SEASON.timestamp()
    for g in data["games"]:
        if g["unixtime"] >= cutoff:
            g.update(complete=0, hscore=0, ascore=0, winnerteamid=None, winner=None)
    return data


def test_initial_load_off_season(conn):
    requests = []
    result = run(conn, OFF_SEASON, requests)
    assert result.ok
    # Next season's fixture, then the last 10 completed seasons (2026 back to 2017).
    assert requested_years(requests) == [2027, 2026, *range(2025, 2016, -1)]
    assert len(db.season_games(conn, 2026)) == 218
    assert len(db.season_games(conn, 2027)) == 218
    assert len(db.teams(conn)) == 18
    assert db.last_sync(conn) == OFF_SEASON


def test_initial_load_mid_season(conn):
    requests = []
    run(conn, MID_SEASON, requests, {"games_2026": mid_season_2026()})
    # Current season in progress: 2016-2025 are the last 10 completed seasons.
    assert requested_years(requests) == [2027, 2026, *range(2025, 2015, -1)]


def test_update_skips_completed_seasons(conn):
    run(conn, OFF_SEASON)
    requests = []
    run(conn, OFF_SEASON + timedelta(days=1), requests)
    years = requested_years(requests)
    assert 2026 not in years
    assert years[0] == 2027


def test_update_picks_up_new_results(conn):
    run(conn, MID_SEASON, overrides={"games_2026": mid_season_2026()})
    assert not db.is_season_complete(conn, 2026)
    result = run(conn, OFF_SEASON)
    assert result.ok
    assert 2026 in result.years_fetched
    assert db.is_season_complete(conn, 2026)


def test_update_picks_up_fixture_changes(conn):
    run(conn, OFF_SEASON)
    fixture = load_fixture("games_2027")
    removed = fixture["games"].pop(0)
    fixture["games"][0]["venue"] = "Moved Venue"
    run(conn, OFF_SEASON, overrides={"games_2027": fixture})
    stored = {g.id: g for g in db.season_games(conn, 2027)}
    assert removed["id"] not in stored
    assert stored[fixture["games"][0]["id"]].venue == "Moved Venue"


def test_offline_first_run(conn):
    result = run(conn, OFF_SEASON, overrides={"teams": httpx.ConnectError("offline")})
    assert not result.ok
    assert db.is_empty(conn)
    assert db.last_sync(conn) is None


def test_offline_update_keeps_existing_data(conn):
    run(conn, OFF_SEASON)
    later = OFF_SEASON + timedelta(days=1)
    result = run(conn, later, overrides={"games_2027": httpx.ConnectError("offline")})
    assert not result.ok
    assert len(db.season_games(conn, 2027)) == 218
    assert db.last_sync(conn) == OFF_SEASON


def test_interrupted_load_keeps_finished_seasons(conn):
    result = run(conn, OFF_SEASON, overrides={"games_2026": httpx.ConnectError("offline")})
    assert not result.ok
    assert len(db.season_games(conn, 2027)) == 218  # fetched before the failure
    requests = []
    run(conn, OFF_SEASON, requests)
    assert 2026 in requested_years(requests)


def test_update_refetches_seasons_stored_without_goals_and_behinds(conn):
    run(conn, OFF_SEASON)
    # As if 2026 was stored before goals and behinds were kept.
    conn.execute("UPDATE games SET hgoals = NULL, hbehinds = NULL WHERE year = 2026")
    conn.commit()
    requests = []
    run(conn, OFF_SEASON + timedelta(days=1), requests)
    assert 2026 in requested_years(requests)
    assert db.has_shots(conn, 2026)
    # Once only: the next update leaves it alone.
    requests = []
    run(conn, OFF_SEASON + timedelta(days=2), requests)
    assert 2026 not in requested_years(requests)


def test_an_empty_answer_keeps_the_stored_season(conn):
    run(conn, OFF_SEASON)
    later = OFF_SEASON + timedelta(days=1)
    result = run(conn, later, overrides={"games_2027": {"games": []}})
    assert result.error == "Squiggle returned no games for 2027"
    assert len(db.season_games(conn, 2027)) == 218
    assert db.last_sync(conn) == OFF_SEASON


def test_only_seasons_with_games_count_as_refreshed(conn):
    result = run(conn, datetime(2027, 5, 1, tzinfo=UTC))  # no 2028 fixture yet
    assert 2027 in result.years_fetched and 2028 not in result.years_fetched
