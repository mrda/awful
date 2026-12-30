# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from contextlib import closing
from dataclasses import replace

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store
from starlette.testclient import TestClient

from awful import db, odds
from awful.matchup import Record
from awful.web import api
from awful.web.app import create_app


@pytest.fixture
def db_path(tmp_path):
    """2026: rounds 1-2 played (ants win both, bees beat dogs once), round 3 live, round 4
    upcoming. Ants are the stronger team, so the consensus gets the played games right."""
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    live = replace(
        game(2026, 3, CATS, DOGS),
        hscore=40,
        ascore=30,
        complete=55,
        hgoals=6,
        hbehinds=4,
        agoals=4,
        abehinds=6,
    )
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
    # Goals and behinds weren't stored for this game: points only.
    assert ants["score"] == {
        "home": 100,
        "away": 60,
        "home_goals": None,
        "home_behinds": None,
        "away_goals": None,
        "away_behinds": None,
    }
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
    assert live["score"] == {
        "home": 40,
        "away": 30,
        "home_goals": 6,
        "home_behinds": 4,
        "away_goals": 4,
        "away_behinds": 6,
    }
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


def test_ladder_for_a_played_round_is_the_real_table(client):
    body = client.get("/api/ladder/2026/2").json()
    assert body["predicted"] is False
    assert all(row["points_for"] is not None for row in body["rows"])


def test_ladder_for_a_round_still_to_play_is_predicted(client):
    # Round 3 is live and round 4 upcoming: their games count as the consensus tips them,
    # on top of rounds 1-2's results, with no scores and so no percentage (R36).
    played = {r["team"]["name"]: r for r in client.get("/api/ladder/2026/2").json()["rows"]}
    body = client.get("/api/ladder/2026/4").json()
    assert body["predicted"] is True
    assert body["label"] == "after Round 4 · 2 games tipped by awful"
    rows = {r["team"]["name"]: r for r in body["rows"]}
    assert sum(r["played"] for r in rows.values()) == sum(r["played"] for r in played.values()) + 4
    assert sum(r["wins"] for r in rows.values()) == sum(r["wins"] for r in played.values()) + 2
    assert all(
        r["points_for"] is None and r["points_against"] is None and r["percentage"] is None
        for r in rows.values()
    )


def test_predicted_ladder_uses_every_result_it_has(tmp_path):
    # Round 2 is half done: Bees' upset win over Ants is in the local data, so it counts as
    # it happened; Cats v Dogs has no result yet (unplayed, or not downloaded), so it counts
    # as the consensus tips it.
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    with conn:
        store(
            conn,
            [
                game(2026, 1, ANTS, BEES, 120, 40),
                game(2026, 1, CATS, DOGS, 80, 70),
                game(2026, 2, BEES, ANTS, 90, 50),  # the real result, against the run of play
                game(2026, 2, CATS, DOGS),  # no result in the local data
            ],
        )
    conn.close()
    body = TestClient(create_app(path)).get("/api/ladder/2026/2").json()
    rows = {r["team"]["name"]: r for r in body["rows"]}
    assert body["predicted"] is True
    assert body["label"] == "after Round 2 · 1 game tipped by awful"
    assert (rows["Bees"]["wins"], rows["Ants"]["losses"]) == (1, 1)  # from the result
    assert rows["Cats"]["wins"] + rows["Dogs"]["wins"] == 2  # round 1's win plus the tip
    assert all(r["played"] == 2 for r in rows.values())


def test_ladder_before_the_season_starts_is_predicted(tmp_path):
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
    assert body["year"] == 2026 and body["predicted"] is True
    assert body["label"] == "after Round 1 · 1 game tipped by awful"
    assert [r["played"] for r in body["rows"]] == [1, 1]
    assert body["rows"][0]["points"] == 4


def test_day_labels_include_the_year(client):
    import re

    for each in client.get("/api/rounds/2026/1").json()["games"]:
        assert re.fullmatch(r"[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}, 2026", each["day"])


def test_consensus_winner_has_a_full_name_to_show(client):
    ants = next(
        g for g in client.get("/api/rounds/2026/1").json()["games"] if g["home"]["id"] == ANTS
    )
    winner = ants["consensus"]["winner"]
    assert winner["display"] and winner["display"] != winner["abbrev"]


def test_each_game_carries_both_teams_form(client):
    body = client.get("/api/rounds/2026/4").json()
    (g,) = body["games"]
    assert body["records_since"] == 2026
    home, away = g["form"]["home"], g["form"]["away"]
    assert home["opponent"]["id"] == CATS and away["opponent"]["id"] == ANTS
    assert home["ladder"]["position"] == 1 and home["ladder"]["of"] == 4
    assert home["ladder_label"] == "Before Round 4"
    assert [r["result"] for r in home["recent"]] == ["W", "W"]  # round 4: last 3 games
    assert home["recent"][0]["opponent"]["id"] == DOGS
    assert home["against"]["played"] == 0
    assert home["meetings"] == []
    assert away["ground"] == {"wins": 1, "losses": 0, "draws": 1, "played": 2, "win_rate": 75.0}


def test_form_in_early_rounds_is_this_season_only(client):
    (g, _) = client.get("/api/rounds/2026/1").json()["games"]
    assert g["form"]["home"]["season_only"] is True
    assert g["form"]["home"]["recent"] == []
    assert g["form"]["home"]["ladder"] is None


def test_seasons_carry_the_saved_weights_and_consensus_constants(db_path, client):
    from awful.engines import change_weights, engine_classes
    from awful.engines.base import CLOSE_MARGIN, HOME_ADJUSTMENT, MARGIN_SCALE

    body = client.get("/api/seasons").json()
    # Tipping Odds is left out: this database has no odds.
    defaults = {
        cls.name: cls.default_weight for cls in engine_classes() if cls.name != "Tipping Odds"
    }
    assert body["weights"] == defaults
    assert list(body["weights"]) == list(defaults)  # awful's engine order breaks ties
    assert body["consensus"] == {
        "margin_scale": MARGIN_SCALE,
        "home_adjustment": HOME_ADJUSTMENT,
        "close_margin": CLOSE_MARGIN,
    }
    conn = db.connect(db_path)
    with conn:
        change_weights(conn, {"Ladder": 70, "Home Ground": 30})
    conn.close()
    assert client.get("/api/seasons").json()["weights"]["Ladder"] == 70


def test_tips_carry_every_engines_tip_for_every_home_and_away_game(db_path, client):
    from awful.engines import load_engines

    body = client.get("/api/tips").json()
    conn = api.open_readonly(db_path)
    try:
        engines = load_engines(conn)
        predictions = api.season_predictions(conn, 2026, engines)
    finally:
        conn.close()
    assert body["engines"] == [e.name for e in engines]
    assert body["points"] == {"win": 4, "draw": 2}
    assert body["seasons"]["2026"] == {"in_progress": True, "last_round": 4}
    assert body["teams"][str(ANTS)]["name"] == "Ants"
    rows = {row[0]: row for row in body["games"]}
    assert len(rows) == 6  # home-and-away games only: no final
    for game_id, made in predictions.items():
        _, year, rnd, home, away, hs, as_, played, tips, short, start, minutes = rows[game_id]
        assert start > 0 and minutes == (160 if played else None)
        assert short == 0  # there are no betting odds here
        for name, tip in zip(body["engines"], tips, strict=True):
            p = made.get(name)
            if p is None:
                assert tip is None  # abstained
            else:
                margin = None if p.margin is None else round(p.margin, 6)
                assert tip == [int(p.winner_id == home), margin]
    first = next(row for row in body["games"] if row[2] == 1 and row[3] == ANTS)
    assert first[5:8] == [100, 60, True]


def test_ladder_says_what_round_it_is_after(client):
    body = client.get("/api/ladder/2026/4").json()
    assert body["after"] == "after Round 4"
    assert body["label"].startswith(body["after"])


def test_team_results_follow_one_team_round_by_round(client):
    body = client.get("/api/teams/2026").json()
    assert body["year"] == 2026
    assert [t["id"] for t in body["teams"]] == [ANTS, BEES, CATS, DOGS]  # by name
    ants = body["rows"][str(ANTS)]
    assert [r["number"] for r in ants] == [1, 2, 3, 4]
    first = ants[0]
    assert first["name"] == "Round 1"
    assert first["game"]["status"] == "played"
    assert first["game"]["home"]["id"] == ANTS and first["game"]["away"]["id"] == BEES
    assert first["game"]["score"]["home"] == 100 and first["game"]["score"]["away"] == 60
    assert first["game"]["consensus"]["winner"]["id"] == ANTS
    assert first["game"]["consensus"]["correct"] is True
    assert first["position"] == 1 and first["predicted"] is False
    # Round 3: Ants have a bye; the ladder after it is predicted, since Cats v Dogs is live.
    # Cats (a win and a draw) are tipped to win it, which takes them past Ants (two wins).
    bye = ants[2]
    assert bye["game"] is None and bye["predicted"] is True and bye["position"] == 2


def test_team_results_show_live_and_upcoming_games(client):
    rows = client.get("/api/teams/2026").json()["rows"]
    live = rows[str(CATS)][2]["game"]
    assert live["status"] == "live"
    assert live["score"]["home"] == 40
    assert live["consensus"]["correct"] is None
    upcoming = rows[str(ANTS)][3]["game"]
    assert upcoming["status"] == "upcoming"
    assert upcoming["score"] is None
    assert upcoming["consensus"]["correct"] is None


def test_team_results_draw_counts_as_correct(client):
    drawn = client.get("/api/teams/2026").json()["rows"][str(CATS)][0]["game"]
    assert drawn["score"]["home"] == drawn["score"]["away"]
    assert drawn["consensus"]["correct"] is True


def test_team_results_unknown_season_is_a_friendly_404(client):
    response = client.get("/api/teams/1999")
    assert response.status_code == 404
    assert "1999" in response.json()["error"]


def test_a_database_path_with_uri_characters_opens(db_path, tmp_path):
    folder = tmp_path / "a#b?c%25"
    folder.mkdir()
    path = db_path.rename(folder / "awful.db")
    assert TestClient(create_app(path)).get("/api/seasons").status_code == 200


def test_a_damaged_database_is_reported(tmp_path):
    path = tmp_path / "bad.db"
    path.write_text("not a database")
    response = TestClient(create_app(path)).get("/api/seasons")
    assert response.status_code == 503
    assert "couldn't be read" in response.json()["error"]


def test_new_odds_refresh_the_kept_answers(client, db_path):
    assert "Tipping Odds" not in client.get("/api/tips").json()["engines"]
    with closing(odds.connect(odds.odds_db_path(db_path))) as live, live:
        g = game(2026, 4, ANTS, CATS)
        price = odds.GameOdds(1.3, 3.5, -20.5, "book")
        odds._insert(live, [odds._row(g, odds.LIVE_SOURCE, "live", 1, price)])
    assert "Tipping Odds" in client.get("/api/tips").json()["engines"]


def test_win_rates_are_left_for_the_page_to_round():
    # Rounded here too, 5 of 11 (45.45%) became 45.5 and then 46.
    assert round(api._record(Record(5, 6, 0))["win_rate"]) == 45


def test_answers_say_when_the_data_changes(db_path, client):
    def stamp(path="/api/seasons"):
        return client.get(path).headers["X-Awful-Data"]

    before = stamp()
    assert before == stamp("/api/rounds/2026/1")
    conn = db.connect(db_path)
    db.set_engine_weights(conn, {"Ladder": 100})
    conn.close()
    assert stamp("/api/rounds/2026/1") != before


def test_an_enormous_round_number_is_just_missing(client):
    assert client.get(f"/api/rounds/2026/{10**20}").status_code == 404
    assert client.get(f"/api/ladder/2026/{10**20}").status_code == 404
