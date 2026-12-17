# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The API-Sports backup data source (SPEC R43), from saved responses."""

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

import awful.cli
from awful import db
from awful.apisports import (
    GAME_ID_OFFSET,
    TEAM_ID_OFFSET,
    ApiSportsClient,
    ApiSportsError,
    games_from_api,
    team_from_api,
    venue_from_api,
)
from awful.cli import app
from awful.sources import SeasonUnavailable
from awful.sync import sync

FIXTURES = Path(__file__).parent / "fixtures" / "apisports"
KEY = "test-key"
runner = CliRunner()


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def transport(requests=None, overrides=None):
    """Serve saved API-Sports responses. Seasons without a saved file answer as the free
    plan does for seasons it doesn't cover."""
    overrides = overrides or {}

    def handler(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        if request.headers.get("x-apisports-key") != KEY:
            return httpx.Response(200, json={"errors": {"token": "Invalid API key."}})
        path = request.url.path.strip("/")
        name = path if path != "games" else f"games_{request.url.params.get('season')}"
        if name in overrides:
            return httpx.Response(200, json=overrides[name])
        file = FIXTURES / f"{name}.json"
        if not file.exists():
            return httpx.Response(200, content=(FIXTURES / "games_2025_plan.json").read_bytes())
        return httpx.Response(200, content=file.read_bytes())

    return httpx.MockTransport(handler)


def client(**kwargs):
    return ApiSportsClient(KEY, transport=transport(**kwargs))


def teams_by_api_id():
    return {t["id"]: team_from_api(t) for t in load("teams")["response"]}


# --- mapping ------------------------------------------------------------------------


def test_every_club_maps_to_squiggles_id_and_name():
    teams = teams_by_api_id()
    assert len(teams) == 18
    assert {t.id for t in teams.values()} == set(range(1, 19))
    assert teams[7].name == "Geelong" and teams[7].abbrev == "GEE"
    assert teams[18].name == "Greater Western Sydney" and teams[18].id == 9


def test_an_unknown_club_gets_an_id_of_its_own():
    team = team_from_api({"id": 19, "name": "Tasmania Devils"})
    assert team.id == TEAM_ID_OFFSET + 19 and team.name == "Tasmania Devils"
    assert team.abbrev == "TAS"


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("Melbourne Cricket Ground", "M.C.G."),
        ("Marvel Stadium", "Docklands"),
        ("Optus Stadium", "Perth Stadium"),
        ("People First Stadium", "Carrara"),
        ("GMHBA Stadium", "Kardinia Park"),
        ("Gabba", "Gabba"),
        (None, ""),
    ],
)
def test_grounds_get_awfuls_names(given, expected):
    assert venue_from_api(given) == expected


def test_2024_season():
    games = games_from_api(load("games_2024")["response"], 2024, teams_by_api_id())
    assert len(games) == 216  # 72 cancelled duplicates left out
    rounds = Counter((g.round, g.roundname, bool(g.is_final)) for g in games)
    assert rounds[(0, "Opening Round", False)] == 4
    assert rounds[(24, "Round 24", False)] == 9
    assert rounds[(25, "Finals Week 1", True)] == 4
    assert rounds[(26, "Semi-Finals", True)] == 2
    assert rounds[(27, "Preliminary Finals", True)] == 2
    assert rounds[(28, "Grand Final", True)] == 1
    assert sorted(g.is_final for g in games if g.round == 25) == [2, 2, 3, 3]

    first = min(games, key=lambda g: g.start)
    assert first.id == GAME_ID_OFFSET + 2952
    assert first.start == datetime(2024, 3, 7, 8, 30, tzinfo=UTC)  # already UTC
    assert (first.hteam_id, first.ateam_id, first.hscore, first.ascore) == (16, 11, 86, 64)
    assert first.winner_id == 16 and first.complete == 100 and first.venue == "S.C.G."

    grand_final = next(g for g in games if g.roundname == "Grand Final")
    assert (grand_final.hteam_id, grand_final.ateam_id) == (16, 2)  # Sydney v Brisbane


def test_2022_season_without_labels_venues_or_utc():
    games = games_from_api(load("games_2022")["response"], 2022, teams_by_api_id())
    assert len(games) == 207
    finals = sorted((g for g in games if g.is_final), key=lambda g: g.start)
    assert [g.round for g in finals] == [24] * 4 + [25] * 2 + [26] * 2 + [27]
    assert all(g.venue == "" for g in games)  # API-Sports has no grounds for 2022
    # Its "UTC" times are Melbourne clock times: Round 1 began at 7:10pm AEDT.
    first = min(games, key=lambda g: g.start)
    assert first.start == datetime(2022, 3, 16, 8, 10, tzinfo=UTC)  # as Squiggle has it


def test_game_states():
    def one(status, home=90, away=80):
        raw = {
            "game": {"id": 1},
            "timestamp": "1767225600",
            "week": 1,
            "round": "Regular Season",
            "venue": "Gabba",
            "status": {"short": status, "long": ""},
            "teams": {"home": {"id": 2, "name": "Brisbane Lions"},
                      "away": {"id": 7, "name": "Geelong Cats"}},
            "scores": {"home": {"score": home}, "away": {"score": away}},
        }  # fmt: skip
        found = games_from_api([raw], 2026, teams_by_api_id())
        return found[0] if found else None

    assert one("NS", None, None).complete == 0
    assert one("NS").hscore == 0  # no score before the game
    assert one("Q3").complete == 62 and one("Q3").winner_id is None
    assert one("FT").winner_id == 2
    assert one("FT", 80, 80).winner_id is None  # a draw
    assert one("CANC") is None


# --- the client ---------------------------------------------------------------------


def test_client_needs_a_key(monkeypatch):
    for name in ("APISPORTS_KEY", "APISPORTS-KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ApiSportsError, match="APISPORTS_KEY"):
        ApiSportsClient()


@pytest.mark.parametrize("name", ["APISPORTS_KEY", "APISPORTS-KEY"])
def test_client_reads_the_key_from_the_environment(monkeypatch, name):
    monkeypatch.setenv(name, KEY)
    with ApiSportsClient(transport=transport()) as api:
        assert len(api.teams()) == 18


def test_a_bad_key_is_an_error():
    with (
        ApiSportsClient("wrong", transport=transport()) as api,
        pytest.raises(ApiSportsError, match="Invalid API key"),
    ):
        api.teams()


def test_a_season_off_the_plan_is_unavailable():
    with client() as api, pytest.raises(SeasonUnavailable, match="2022 to 2024"):
        api.games(2026)


def test_teams_are_fetched_once_per_client():
    requests = []
    with client(requests=requests) as api:
        api.games(2024)
        api.games(2022)
        api.teams()
    paths = [r.url.path for r in requests]
    assert paths.count("/teams") == 1
    params = [dict(r.url.params) for r in requests if r.url.path == "/games"]
    assert params == [{"league": "1", "season": "2024"}, {"league": "1", "season": "2022"}]


# --- sync and the CLI ---------------------------------------------------------------


def test_sync_stores_what_the_plan_allows(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    with client() as api:
        result = sync(conn, api, now=datetime(2026, 12, 17, tzinfo=UTC))
    assert result.ok
    assert sorted(result.years_fetched) == [2022, 2024]  # 2023 isn't saved in the fixtures
    assert 2026 in result.unavailable and 2027 in result.unavailable
    assert db.stored_years(conn) == [2022, 2024]
    assert {t.name for t in db.teams(conn)} >= {"Geelong", "Sydney"}
    conn.close()


@pytest.fixture
def apisports(monkeypatch):
    real = awful.cli._client

    def fake(source="squiggle"):
        if source == "apisports":
            return ApiSportsClient(transport=transport())
        return real(source)

    monkeypatch.setattr(awful.cli, "_client", fake)


def test_update_from_apisports(apisports, monkeypatch, tmp_path):
    monkeypatch.setenv("APISPORTS_KEY", KEY)
    path = tmp_path / "awful.db"
    result = runner.invoke(app, ["--db", str(path), "--source", "apisports", "update"])
    assert result.exit_code == 0, result.output
    assert "Up to date · 2022, 2024" in result.output
    assert "API-Sports couldn't provide" in result.output
    assert "Free plans do not have access" in result.output


def test_update_from_apisports_without_a_key(apisports, monkeypatch, tmp_path):
    for name in ("APISPORTS_KEY", "APISPORTS-KEY"):
        monkeypatch.delenv(name, raising=False)
    result = runner.invoke(
        app, ["--db", str(tmp_path / "awful.db"), "--source", "APISports", "update"]
    )
    assert result.exit_code == 1
    assert "set APISPORTS_KEY" in result.output


def test_unknown_source_is_rejected(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "awful.db"), "--source", "afl", "update"])
    assert result.exit_code == 2
    assert "squiggle" in result.output and "apisports" in result.output
