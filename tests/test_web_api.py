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


def test_round_detail_carries_each_engines_explanation(client):
    explanations = client.get("/api/rounds/2026/2").json()["explanations"]
    assert "Margin Rating" in explanations
    assert all(len(row) == 2 for row in explanations["Margin Rating"])


def test_round_tally_counts_draws_as_correct(client):
    body = client.get("/api/rounds/2026/1").json()
    consensus = next(t for t in body["tally"] if t["name"] == "Consensus")
    assert consensus["correct"] == 2 and consensus["tipped"] == 2  # the draw counts as right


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


def test_season_tally_runs_through_the_round(client):
    # Rounds 1 and 2 are played (2 of 2 right each, the draw counting as right); round 3's
    # live game and round 4's games aren't played, and the final never counts (R35).
    seasons = {n: client.get(f"/api/rounds/2026/{n}").json()["season"] for n in (1, 2, 3, 4)}
    assert seasons[1] == {"correct": 2, "tipped": 2, "so_far": True}
    assert seasons[2] == seasons[3] == seasons[4] == {"correct": 4, "tipped": 4, "so_far": True}


def test_season_tally_for_a_finished_season_adds_up_its_rounds(tmp_path):
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    with conn:
        store(
            conn,
            [
                game(2025, 1, ANTS, BEES, 100, 60),
                game(2025, 1, CATS, DOGS, 50, 90),
                game(2025, 2, ANTS, DOGS, 60, 95),  # an upset or two along the way
                game(2025, 2, BEES, CATS, 80, 40),
                game(2025, 3, ANTS, CATS, 70, 75),
                game(2025, 27, DOGS, ANTS, 80, 60, is_final=1),
            ],
        )
    conn.close()
    client = TestClient(create_app(path))
    rounds = [client.get(f"/api/rounds/2025/{n}").json() for n in (1, 2, 3)]
    tallies = [next(t for t in r["tally"] if t["name"] == "Consensus") for r in rounds]
    season = rounds[-1]["season"]
    assert season["tipped"] == 5 and not season["so_far"]
    assert season["correct"] == sum(t["correct"] for t in tallies)


def test_season_tally_waits_for_the_first_result(tmp_path):
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    with conn:
        store(conn, [game(2025, 1, ANTS, BEES, 100, 60), game(2026, 1, BEES, CATS)])
    conn.close()
    assert TestClient(create_app(path)).get("/api/rounds/2026/1").json()["season"] is None


def test_ladder_matches_the_round_it_is_shown_for(client):
    body = client.get("/api/ladder/2026/2").json()
    assert body["label"].startswith("after Round 2")
    assert [row["position"] for row in body["rows"]] == list(range(1, len(body["rows"]) + 1))
    assert all(row["team"]["display"] for row in body["rows"])
    before = client.get("/api/ladder/2026/1").json()
    assert before["label"].startswith("after Round 1")
    assert before["rows"] != body["rows"]  # the table moves on after round 2


def test_ladder_percentage_is_null_before_any_points_against(client):
    rows = client.get("/api/ladder/2026/1").json()["rows"]
    assert all(row["percentage"] is None or isinstance(row["percentage"], float) for row in rows)


def test_ladder_unknown_round_is_a_friendly_404(client):
    assert client.get("/api/ladder/1990/1").status_code == 404
    response = client.get("/api/ladder/2026/99")
    assert response.status_code == 404 and "error" in response.json()


def test_ladder_before_the_season_starts_is_last_seasons_final_table(tmp_path):
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    with conn:
        store(
            conn,
            [
                game(2025, 1, ANTS, BEES, 100, 60),
                game(2025, 2, ANTS, CATS, 90, 50),
                game(2026, 1, BEES, CATS),  # 2026 has not started
            ],
        )
    conn.close()
    body = TestClient(create_app(path)).get("/api/ladder/2026/1").json()
    assert body["year"] == 2025
    assert body["label"] == "final · 2026 season yet to start"
    assert body["rows"][0]["team"]["name"] == "Ants"  # undefeated in 2025
    assert body["rows"][0]["played"] == 2
