# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""awful's tipping record (SPEC R44): `awful results`, its API and its static file."""

import json
from dataclasses import replace

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from rich.console import Console
from starlette.testclient import TestClient
from typer.testing import CliRunner

import awful.results
from awful import db
from awful.cli import app
from awful.engines import Engine, Prediction
from awful.evaluation import CONSENSUS, evaluate
from awful.ladder import ladder
from awful.render import results_view
from awful.results import SeasonResult, season_results, total
from awful.static import build
from awful.web import api
from awful.web.app import create_app

runner = CliRunner()


class Home(Engine):
    name = "Home"
    description = ""

    def predict(self, matchup):
        return Prediction(matchup.home_id, margin=10)


class Away(Engine):
    name = "Away"
    description = ""

    def predict(self, matchup):
        return Prediction(matchup.away_id, margin=10)


GAMES = [
    # 2025: home teams win both games of round 1, away teams both games of round 2.
    game(2025, 1, ANTS, BEES, 90, 80),
    game(2025, 1, CATS, DOGS, 80, 70, day=1),
    game(2025, 2, ANTS, CATS, 60, 70),
    game(2025, 2, BEES, DOGS, 50, 90, day=1),
    game(2025, 30, ANTS, DOGS, 100, 50, is_final=1),  # finals don't count
    # 2026: one played game (a draw, which counts as correct), one still to play.
    game(2026, 1, ANTS, BEES, 70, 70),
    game(2026, 2, CATS, DOGS),
]


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "awful.db")
    with connection:
        store(connection, GAMES)
    yield connection
    connection.close()


@pytest.fixture
def home_then_away(monkeypatch):
    """Round 1 used the Home engine only, later rounds the Away engine only."""

    def weights(conn, season):
        return {g.round: ({"Home": 100} if g.round == 1 else {"Away": 100}) for g in season}

    monkeypatch.setattr(awful.results, "round_weights", weights)


def test_each_round_uses_the_weights_in_force_then(conn, home_then_away):
    results = season_results(conn, [Home(conn), Away(conn)])
    assert results == [
        SeasonResult(2026, 1, 1, in_progress=True, best_streak=1),  # the draw
        SeasonResult(2025, 4, 4, in_progress=False, best_streak=4),  # right in both rounds
    ]
    assert results[1].percentage == 100


def test_the_same_weights_throughout_score_worse(conn, monkeypatch):
    monkeypatch.setattr(
        awful.results,
        "round_weights",
        lambda conn, season: {g.round: {"Home": 100} for g in season},
    )
    results = season_results(conn, [Home(conn), Away(conn)])
    assert [(r.year, r.correct, r.games) for r in results] == [(2026, 1, 1), (2025, 2, 4)]


def test_shares_its_scoring_with_awful_engines(conn):
    """With one set of weights throughout, results and evaluate() agree exactly."""
    results = season_results(conn)
    evaluation = evaluate(conn)
    for r in results:
        score = evaluation.by_season[r.year][CONSENSUS]
        assert (r.correct, r.games) == (score.correct, score.tips)


def test_total():
    assert total([]) is None
    overall = known(total([SeasonResult(2026, 3, 4, True, 2), SeasonResult(2025, 6, 8, False, 5)]))
    assert (overall.correct, overall.games, overall.in_progress) == (9, 12, True)
    assert overall.percentage == 75
    assert overall.best_streak == 5  # the longest of all


def test_no_played_games(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    with conn:
        store(conn, [game(2026, 1, ANTS, BEES)])
    assert season_results(conn) == []
    conn.close()


# --- the CLI ------------------------------------------------------------------------


def test_awful_results(conn, tmp_path, home_then_away, monkeypatch):
    monkeypatch.setattr(awful.results, "evaluate", _with_engines(evaluate, Home, Away))
    result = runner.invoke(
        app, ["--db", str(tmp_path / "awful.db"), "results"], env={"COLUMNS": "90"}
    )
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert "awful's tipping record" in lines[0]
    assert any(line.split()[:5] == ["2026", "so", "far", "1", "/"] for line in lines)
    assert any(line.split()[:6] == ["2025", "4", "/", "4", "100.0%", "79.7%"] for line in lines)
    assert any(line.split()[:5] == ["All", "5", "/", "5", "100.0%"] for line in lines)
    assert "Draws count as correct" in result.output


def test_awful_results_colours_the_best_and_worst_seasons():
    results = [
        SeasonResult(2027, 1, 10, in_progress=True),  # lowest, but not finished
        SeasonResult(2026, 7, 10, in_progress=False),
        SeasonResult(2025, 8, 10, in_progress=False),
        SeasonResult(2024, 6, 10, in_progress=False),
    ]
    console = Console(width=90, force_terminal=True, color_system="standard")
    with console.capture() as capture:
        console.print(results_view(results, total(results), {}, console))
    text = capture.get()
    green, red = "\x1b[1;32m", "\x1b[1;31m"
    assert f"{green}80.0%" in text and f"{red}60.0%" in text
    assert text.count(green) == text.count(red) == 1


def test_awful_results_with_nothing_played(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "empty.db"), "results"])
    assert result.exit_code == 0
    assert "No played games to score yet" in result.output


def _with_engines(real, *classes):
    def run(conn, engines=None, **kwargs):
        return real(conn, [cls(conn) for cls in classes], **kwargs)

    return run


# --- the web page -------------------------------------------------------------------


def test_api_results(conn, home_then_away):
    body = api.results(conn, [Home(conn), Away(conn)])
    tops = [s.pop("top") for s in body["seasons"]]
    assert [s.pop("best_tipping") for s in body["seasons"]] == [74.8, 79.7]  # R55
    assert [s.pop("best_streak") for s in body["seasons"]] == [1, 4]  # R54
    assert body["total"].pop("best_streak") == 4
    assert body["seasons"] == [
        {"year": 2026, "correct": 1, "games": 1, "percentage": 100.0, "in_progress": True},
        {"year": 2025, "correct": 4, "games": 4, "percentage": 100.0, "in_progress": False},
    ]
    # Top of the ladder: Ants lead 2026 on name order after drawing with Bees; Cats
    # won both their 2025 games, and the final doesn't count.
    assert [(t["team"]["name"], t["wins"], t["draws"], t["played"]) for t in tops] == [
        ("Ants", 0, 1, 1),
        ("Cats", 2, 0, 2),
    ]
    assert tops[1]["team"]["colours"]
    assert body["total"] == {"correct": 5, "games": 5, "percentage": 100.0, "in_progress": True}


def test_server_answers_and_keeps_the_answer(conn, tmp_path, monkeypatch):
    calls = []
    real = api.results

    def counted(connection, engines=None):
        calls.append(1)
        return real(connection, engines)

    monkeypatch.setattr(api, "results", counted)
    client = TestClient(create_app(tmp_path / "awful.db"))
    first = client.get("/api/results")
    assert first.status_code == 200
    assert [s["year"] for s in first.json()["seasons"]] == [2026, 2025]
    assert client.get("/api/results").json() == first.json()
    assert len(calls) == 1  # the database hasn't changed
    with conn:
        store(conn, [*GAMES[:-1], game(2026, 2, CATS, DOGS, 90, 60)])
    client.get("/api/results")
    assert len(calls) == 2  # it has now


def test_static_site_saves_the_results(conn, tmp_path):
    site = tmp_path / "site"
    build(tmp_path / "awful.db", site)
    saved = json.loads((site / "data/results.json").read_text())
    assert saved == json.loads(json.dumps(api.results(conn)))


def test_the_menu_has_ladder_results_and_consensus_in_that_order(tmp_path):
    page = TestClient(create_app(tmp_path / "awful.db")).get("/").text
    assert 'id="results-open"' in page and 'id="results-dialog"' in page
    menu = page[page.index('id="site-menu"') :]
    menu = menu[: menu.index("</div>")]
    order = [menu.index(f'id="{item}-open"') for item in ("ladder", "results", "weights")]
    assert order == sorted(order)
    assert page.index('id="theme-toggle"') < page.index('id="menu-open"')  # menu at far right


# --- a season under way -------------------------------------------------------------


def _part_way_through_2027():
    """2026 played in full; 2027 stopped part-way through round 7: rounds 1-6 played (12
    games), then one of round 7's games played and one in play, with rounds 8-9 to come."""
    pairs = [(ANTS, BEES), (CATS, DOGS), (ANTS, CATS), (BEES, DOGS), (ANTS, DOGS), (BEES, CATS)]
    games = []
    for year in (2026, 2027):
        for rnd in range(1, 10):
            for slot in range(2):
                home, away = pairs[(rnd * 2 + slot) % len(pairs)]
                if year == 2026 or rnd < 7 or (rnd == 7 and slot == 0):
                    hscore, ascore = (90, 60) if (rnd + slot) % 3 else (60, 90)
                    games.append(game(year, rnd, home, away, hscore, ascore, day=slot))
                elif rnd == 7:  # in play: not counted until it's over
                    live = game(year, rnd, home, away, day=slot)
                    games.append(replace(live, hscore=40, ascore=35, complete=60))
                else:
                    games.append(game(year, rnd, home, away, day=slot))
    return games


@pytest.fixture
def mid_season(tmp_path):
    path = tmp_path / "mid.db"
    connection = db.connect(path)
    with connection:
        store(connection, _part_way_through_2027())
    yield connection, path
    connection.close()


def test_a_season_in_progress_counts_the_games_played_so_far(mid_season):
    conn, _ = mid_season
    latest = season_results(conn)[0]
    assert (latest.year, latest.games, latest.in_progress) == (2027, 13, True)
    assert 0 < latest.correct <= 13
    # The same count as the round view's "season so far" line after round 7.
    detail = api.round_detail(conn, 2027, 7)
    assert (detail["season"]["correct"], detail["season"]["tipped"]) == (latest.correct, 13)
    assert detail["season"]["so_far"] is True


def test_awful_results_shows_a_season_in_progress(mid_season):
    conn, path = mid_season
    latest = season_results(conn)[0]
    result = runner.invoke(app, ["--db", str(path), "results"], env={"COLUMNS": "90"})
    assert result.exit_code == 0, result.output
    row = next(line.split() for line in result.output.splitlines() if line.startswith("2027"))
    assert row[:6] == ["2027", "so", "far", str(latest.correct), "/", "13"]
    assert row[7] == "–"  # no best tipper known yet (R55)


def test_awful_results_fits_a_narrow_terminal(mid_season):
    """Longer headings go first, then the bars, then the counts; the percentages stay."""
    _, path = mid_season

    def table(width):
        result = runner.invoke(app, ["--db", str(path), "results"], env={"COLUMNS": str(width)})
        lines = result.output.splitlines()
        rows = [n for n in lines if n.startswith(("Season", "2026"))]
        assert all(len(n.rstrip()) <= width for n in rows)
        return rows

    full, wide, medium, narrow = table(90), table(68), table(50), table(36)
    assert "Best Tipper" in full[0] and "Best Streak" in full[0] and "━" in full[1]
    assert "Best Tipper" not in wide[0] and "━" in wide[1]
    assert "/" in medium[1] and "━" not in medium[1]
    assert "Best Tipper" not in narrow[0] and "Best" in narrow[0]
    assert "Streak" in narrow[0] and "/" not in narrow[1]
    assert "74.8%" in wide[1] and "74.8%" in medium[1] and "74.8%" in narrow[1]


def test_web_shows_a_season_in_progress(mid_season, tmp_path):
    conn, path = mid_season
    latest = season_results(conn)[0]
    expected = {
        "year": 2027,
        "correct": latest.correct,
        "games": 13,
        "percentage": round(latest.percentage, 1),
        "in_progress": True,
        "best_streak": latest.best_streak,
        "best_tipping": None,  # not known yet (R55)
    }
    leader = ladder(conn, 2027)[0]  # on top so far
    served = TestClient(create_app(path)).get("/api/results").json()
    served_top = served["seasons"][0].pop("top")
    top = (served_top["team"]["id"], served_top["wins"], served_top["draws"], served_top["played"])
    assert top == (leader.team_id, leader.wins, leader.draws, leader.played)
    assert served["seasons"][0] == expected
    assert served["total"]["in_progress"] is True
    site = tmp_path / "site"
    build(path, site)
    assert json.loads((site / "data/results.json").read_text())["seasons"][0] == {
        **expected,
        "top": served_top,
    }
