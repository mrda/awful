# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store
from rich.console import Console

from awful import db
from awful.engines import Engine, Prediction
from awful.evaluation import CONSENSUS, Score, evaluate
from awful.render import engines_view


class HomeBy10(Engine):
    name = "Home by 10"
    description = ""

    def predict(self, matchup):
        return Prediction(matchup.home_id, margin=10)


class AwayNoMargin(Engine):
    name = "Away"
    description = ""

    def predict(self, matchup):
        return Prediction(matchup.away_id)


class AntsOnly(Engine):
    """Abstains unless Ants are playing."""

    name = "Ants"
    description = ""

    def predict(self, matchup):
        if ANTS not in (matchup.home_id, matchup.away_id):
            return None
        return Prediction(ANTS, margin=5)


class Peeker(Engine):
    """Records how many results it could see, to check nothing leaks from the future."""

    name = "Peeker"
    description = ""
    seen: list[int] = []

    def predict(self, matchup):
        visible = self.conn.execute(
            "SELECT COUNT(*) FROM games WHERE complete = 100 AND start_unix < ?",
            (int(matchup.start.timestamp()),),
        ).fetchone()[0]
        Peeker.seen.append(visible)
        return Prediction(matchup.home_id)


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    store(
        conn,
        [
            game(2025, 1, ANTS, BEES, 100, 80),  # home wins by 20
            game(2025, 2, CATS, DOGS, 60, 90),  # away wins by 30
            game(2026, 1, ANTS, CATS, 70, 70),  # draw
            game(2026, 2, BEES, ANTS, 50, 40),  # home wins by 10
            game(2026, 3, ANTS, DOGS),  # unplayed: not scored
            game(2026, 25, ANTS, BEES, 1, 99, is_final=2),  # finals: not scored
        ],
    )
    yield conn
    conn.close()


def run(conn, *engine_classes, weights=None):
    engines = [cls(conn) for cls in engine_classes]
    weights = weights or {e.name: 1.0 for e in engines}
    return evaluate(conn, engines, weights)


def test_counts_correct_tips_with_draws_correct(conn):
    result = run(conn, HomeBy10, AwayNoMargin)
    home, away = result.overall["Home by 10"], result.overall["Away"]
    assert (home.games, home.tips, home.correct) == (4, 4, 3)  # wins x2 + draw
    assert (away.games, away.tips, away.correct) == (4, 4, 2)  # away win + draw
    assert result.seasons == [2026, 2025]


def test_margin_error(conn):
    result = run(conn, HomeBy10, AwayNoMargin)
    # Home by 10 vs actual home margins 20, -30, 0, 10.
    assert result.overall["Home by 10"].mean_margin_error == pytest.approx((10 + 40 + 10 + 0) / 4)
    assert result.overall["Away"].mean_margin_error is None


def test_abstentions_scored_on_tipped_games_only(conn):
    result = run(conn, AntsOnly)
    ants = result.overall["Ants"]
    assert (ants.games, ants.tips, ants.correct) == (4, 3, 2)  # won, drew, lost


def test_by_season(conn):
    result = run(conn, HomeBy10)
    assert result.by_season[2025]["Home by 10"].correct == 1
    assert result.by_season[2026]["Home by 10"].correct == 2


def test_consensus_uses_weights(conn):
    heavy_home = run(conn, HomeBy10, AwayNoMargin, weights={"Home by 10": 70, "Away": 30})
    heavy_away = run(conn, HomeBy10, AwayNoMargin, weights={"Home by 10": 30, "Away": 70})
    assert heavy_home.overall[CONSENSUS].correct == 3
    assert heavy_away.overall[CONSENSUS].correct == 2
    assert heavy_home.names[0] == CONSENSUS


def test_engines_never_see_future_results(conn):
    Peeker.seen = []
    run(conn, Peeker)
    assert Peeker.seen == [0, 1, 2, 3]


def test_empty_database(tmp_path):
    conn = db.connect(tmp_path / "empty.db")
    result = evaluate(conn)
    assert result.seasons == [] and result.overall[CONSENSUS].games == 0
    console = Console(width=80, record=True, color_system=None)
    console.print(engines_view(result, {}, console))
    assert "No completed games" in console.export_text()
    conn.close()


def test_score_accuracy_none_without_tips():
    assert Score().accuracy is None


@pytest.mark.parametrize("width", [60, 80, 120])
def test_engines_view_fits(conn, width):
    from awful.engines import consensus_weights, load_engines

    result = evaluate(conn, load_engines(conn))
    console = Console(width=width, record=True, color_system=None)
    console.print(engines_view(result, consensus_weights(conn), console))
    out = console.export_text()
    assert "Engine results" in out and "4 home-and-away games, 2025–2026" in out
    assert "Accuracy by season" in out and "2025" in out
    assert "…" not in out
    assert max(len(line.rstrip()) for line in out.splitlines()) <= width
