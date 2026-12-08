# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from dataclasses import replace

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store
from starlette.testclient import TestClient

from awful import db
from awful.web import api
from awful.web.app import create_app


@pytest.fixture
def db_path(tmp_path):
    """2026: rounds 1-2 played (ants win both, bees beat dogs once), round 3 live, round 4
    upcoming. Ants are the stronger team, so the consensus gets the played games right."""
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    live = replace(game(2026, 3, CATS, DOGS), hscore=40, ascore=30, complete=55)
    games = [
        game(2026, 1, ANTS, BEES, 100, 60),
        game(2026, 1, CATS, DOGS, 70, 70),  # a draw
        game(2026, 2, ANTS, DOGS, 90, 50),
        game(2026, 2, BEES, CATS, 40, 80),
        live,
        game(2026, 4, ANTS, CATS),
        game(2026, 30, ANTS, BEES, 80, 70, is_final=1),  # finals never count
    ]
    with conn:  # store() only stages the writes; commit them as sync does
        store(conn, games)
    conn.close()
    return path


@pytest.fixture
def client(db_path):
    return TestClient(create_app(db_path))


def test_seasons_lists_rounds_with_progress(client):
    body = client.get("/api/seasons").json()
    (season,) = body["seasons"]
    assert season["year"] == 2026
    rounds = {r["number"]: r for r in season["rounds"]}
    assert rounds[1]["played"] == 2 and rounds[1]["total"] == 2
    assert rounds[3]["played"] == 0 and rounds[3]["total"] == 1  # live counts as unplayed
    assert 30 not in rounds  # finals aren't listed as rounds


def test_default_round_comes_from_round_to_show(client, monkeypatch):
    from awful.rounds import Round

    monkeypatch.setattr(api, "round_to_show", lambda conn: Round(2026, 4, "Round 4", []))
    assert client.get("/api/seasons").json()["default"] == {"year": 2026, "number": 4}


def test_played_round_has_results_and_ticks(client):
    body = client.get("/api/rounds/2026/1").json()
    assert body["played"] == 2 and body["total"] == 2
    ants = next(g for g in body["games"] if g["home"]["id"] == ANTS)
    assert ants["status"] == "played"
    assert ants["score"] == {"home": 100, "away": 60}
    assert ants["winner"]["id"] == ANTS and ants["margin"] == 40
    assert ants["consensus"]["correct"] is True
    assert [e["name"] for e in ants["engines"]][0] == "Margin Rating"  # heaviest first


def test_draw_is_marked_and_counts_as_correct(client):
    body = client.get("/api/rounds/2026/1").json()
    draw = next(g for g in body["games"] if g["is_draw"])
    assert draw["winner"] is None and draw["consensus"]["correct"] is True


def test_live_game_shows_score_without_a_verdict(client):
    body = client.get("/api/rounds/2026/3").json()
    (live,) = body["games"]
    assert live["status"] == "live"
    assert live["score"] == {"home": 40, "away": 30}
    assert live["consensus"]["correct"] is None
    assert all(e["tip"] is None or e["tip"]["correct"] is None for e in live["engines"])


def test_upcoming_round_has_tips_but_no_score(client):
    body = client.get("/api/rounds/2026/4").json()
    (upcoming,) = body["games"]
    assert upcoming["status"] == "upcoming"
    assert upcoming["score"] is None and upcoming["winner"] is None
    assert upcoming["consensus"]["winner"]["id"] == ANTS
    assert upcoming["consensus"]["correct"] is None


def test_engine_abstention_is_reported(client):
    body = client.get("/api/rounds/2026/4").json()
    assert all("abstained" in e and "tip" in e for e in body["games"][0]["engines"])


def test_round_tally_counts_played_games_only(client):
    body = client.get("/api/rounds/2026/2").json()
    consensus = next(t for t in body["tally"] if t["name"] == "Consensus")
    assert consensus["tipped"] == 2 and consensus["correct"] == 2


def test_season_tally_is_up_to_and_including_the_round(client):
    past = client.get("/api/rounds/2026/2").json()["season_tally"]
    assert past["tipped"] == 4  # rounds 1 and 2, all played; finals excluded
    current = client.get("/api/rounds/2026/3").json()["season_tally"]
    assert current == past  # round 3 is live, so nothing from it counts yet
    future = client.get("/api/rounds/2026/4").json()["season_tally"]
    assert future == past  # an upcoming round counts the games before it


def test_season_tally_counts_draws_as_correct(client):
    body = client.get("/api/rounds/2026/1").json()
    assert body["season_tally"] == {"correct": 2, "tipped": 2}  # the draw counts as right


def test_unknown_season_and_round_are_friendly_404s(client):
    missing_year = client.get("/api/rounds/1990/1")
    assert missing_year.status_code == 404
    assert missing_year.json() == {"error": "No 1990 season in the local data."}
    missing_round = client.get("/api/rounds/2026/30")
    assert missing_round.status_code == 404
    assert "No 2026 round 30" in missing_round.json()["error"]


def test_no_database_is_a_503(tmp_path):
    client = TestClient(create_app(tmp_path / "none.db"))
    response = client.get("/api/seasons")
    assert response.status_code == 503
    assert "awful update" in response.json()["error"]


def test_api_never_writes_to_the_database(db_path, client):
    before = db_path.read_bytes()
    for url in ("/api/seasons", "/api/rounds/2026/1", "/api/rounds/2026/4"):
        assert client.get(url).status_code == 200
    assert db_path.read_bytes() == before
