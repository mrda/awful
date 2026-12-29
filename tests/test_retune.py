# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import random

import numpy as np
import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store
from typer.testing import CliRunner

from awful import db
from awful.cli import app
from awful.engines import Prediction, consensus
from awful.evaluation import Score
from awful.retune import (
    HALF_LIFE,
    _better,
    build_cache,
    collect,
    recency,
    retune,
    score,
    score_many,
    search,
    to_percentages,
)

NAMES = ["A", "B", "C", "D"]


def season(year, results):
    """Games for `year`: (home, away, hscore, ascore) tuples, one round each."""
    return [game(year, i + 1, h, a, hs, as_) for i, (h, a, hs, as_) in enumerate(results)]


def random_world(seed, games_per_year=30, years=(2024, 2025)):
    """Random games and random engine tips, with abstentions, no-margin tips and draws."""
    rng = random.Random(seed)
    games, tips = [], []
    for year in years:
        for i in range(games_per_year):
            home, away = rng.sample([ANTS, BEES, CATS, DOGS], 2)
            hs = rng.choice([60, 80, 100])
            as_ = rng.choice([60, 80, 100, hs])
            games.append(game(year, i + 1, home, away, hs, as_))
            row = {}
            for name in NAMES:
                roll = rng.random()
                if roll < 0.15:
                    continue  # abstains
                winner = rng.choice([home, away])
                margin = None if roll < 0.25 else float(rng.randint(1, 40))
                row[name] = Prediction(winner, margin=margin)
            tips.append(row)
    return games, tips


def reference(games, tips, weights):
    """The score `evaluation.evaluate` would give, from the real consensus function."""
    result = Score()
    for g, row in zip(games, tips, strict=True):
        result.add(g, consensus(g.hteam_id, row, weights))
    return result


@pytest.mark.parametrize("seed", range(5))
def test_vectorised_scoring_matches_the_real_consensus(seed):
    games, tips = random_world(seed)
    cache = build_cache(NAMES, games, tips)
    rng = np.random.default_rng(seed)
    weights = np.vstack(
        [rng.integers(1, 40, size=4) for _ in range(8)] + [np.full(4, 25), np.array([97, 1, 1, 1])]
    ).astype(float)
    weights = weights / weights.sum(axis=1, keepdims=True) * 100
    correct, error, tipped = score_many(cache, weights)
    for i, row in enumerate(weights):
        expected = reference(games, tips, dict(zip(NAMES, row, strict=True)))
        assert correct[i] == expected.correct
        assert tipped == expected.tips
        assert error[i] == pytest.approx(expected.mean_margin_error)


def test_ties_go_to_the_bigger_margin_then_the_home_team():
    g = game(2026, 1, ANTS, BEES, 90, 80)
    tips = [{"A": Prediction(ANTS, margin=5.0), "B": Prediction(BEES, margin=20.0)}]
    cache = build_cache(["A", "B"], [g], tips)
    even = np.array([[50.0, 50.0]])
    assert score_many(cache, even)[0][0] == 0  # equal votes: Bees' bigger margin wins
    tips = [{"A": Prediction(ANTS), "B": Prediction(BEES)}]
    cache = build_cache(["A", "B"], [g], tips)
    assert score_many(cache, even)[0][0] == 1  # no margins: the home team


def test_games_nobody_tips_are_not_counted():
    g = game(2026, 1, ANTS, BEES, 90, 80)
    cache = build_cache(["A"], [g], [{}])
    correct, _, tipped = score_many(cache, np.array([[100.0]]))
    assert tipped == 0 and correct[0] == 0


def test_correct_tips_come_before_margin_error():
    assert _better(10, 99.0, 9, 1.0)  # one more tip beats any margin
    assert not _better(9, 1.0, 10, 99.0)
    assert _better(10, 5.0, 10, 6.0)  # same tips: the smaller margin error wins
    assert not _better(10, 6.0, 10, 5.0)
    assert not _better(10, 5.0, 10, 5.0)


def test_recent_seasons_count_more_while_searching():
    weights = recency(np.array([2026, 2026 - HALF_LIFE, 2026 - 2 * HALF_LIFE]))
    assert weights == pytest.approx([1.0, 0.5, 0.25])


def test_game_weights_weight_correct_tips_and_margin_error():
    games = [game(2025, 1, ANTS, BEES, 90, 80), game(2026, 1, ANTS, BEES, 80, 90)]
    tips = [{"A": Prediction(ANTS, margin=10.0)}] * 2
    cache = build_cache(["A"], games, tips)
    plain = score_many(cache, np.array([[100.0]]))
    weighted = score_many(cache, np.array([[100.0]]), np.array([0.25, 1.0]))
    assert plain[0][0] == 1
    assert weighted[0][0] == pytest.approx(0.25)  # only the down-weighted game was right
    assert weighted[2] == plain[2] == 2  # games tipped are never weighted


def test_search_favours_recent_seasons_but_reports_plain_counts():
    # A is right in the old season, B in the recent one: recency should pick B.
    old = [game(2020, i + 1, ANTS, BEES, 90, 80) for i in range(3)]
    new = [game(2026, i + 1, ANTS, BEES, 80, 90) for i in range(2)]
    tips = [{"A": Prediction(ANTS, margin=10.0), "B": Prediction(BEES, margin=10.0)}] * 5
    cache = build_cache(["A", "B"], old + new, tips)
    best = search(cache, [[50, 50]], floor=1, restarts=0, seed=0)
    assert best.weights["B"] > best.weights["A"]
    assert best.correct == 2 and isinstance(best.correct, int)


def test_to_percentages_is_whole_percents_with_a_floor():
    weights = to_percentages([25, 12, 10, 3], floor=3)
    assert weights.sum() == 100 and weights.min() >= 3
    assert weights.dtype.kind == "i"
    assert list(to_percentages([1, 1, 1, 1], floor=3)) == [25, 25, 25, 25]
    assert to_percentages([0, 0, 0, 100], floor=3).min() == 3


def test_to_percentages_rejects_an_impossible_floor():
    with pytest.raises(ValueError):
        to_percentages([1, 1, 1], floor=40)
    with pytest.raises(ValueError):
        to_percentages([1, 1, 1], floor=0)  # every engine keeps at least 1%


def good_and_bad_engines(rows=40):
    """A tips every winner, B is always wrong, C and D flip a coin."""
    rng = random.Random(7)
    games, tips = [], []
    for i in range(rows):
        home, away = (ANTS, BEES) if i % 2 else (CATS, DOGS)
        hs, as_ = (100, 60) if rng.random() < 0.5 else (60, 100)
        g = game(2026, i + 1, home, away, hs, as_)
        winner, loser = (home, away) if hs > as_ else (away, home)
        games.append(g)
        tips.append(
            {
                "A": Prediction(winner, margin=40.0),
                "B": Prediction(loser, margin=40.0),
                "C": Prediction(rng.choice([home, away]), margin=10.0),
                "D": Prediction(rng.choice([home, away]), margin=10.0),
            }
        )
    return games, tips


def test_search_puts_the_weight_on_the_engine_that_is_right():
    games, tips = good_and_bad_engines()
    cache = build_cache(NAMES, games, tips)
    best = search(cache, [[25, 25, 25, 25]], floor=3, restarts=3, seed=0)
    assert best.correct == best.tipped == len(games)  # a perfect tipster exists
    assert best.weights["A"] > best.weights["B"]
    assert sum(best.weights.values()) == 100
    assert min(best.weights.values()) >= 3


def test_search_breaks_ties_on_margin_error():
    # A and B always agree (and are always right); A's margin is spot on, B's is far off.
    games, tips = [], []
    for i in range(20):
        g = game(2026, i + 1, ANTS, BEES, 100, 70)  # the home team wins by 30
        games.append(g)
        tips.append({"A": Prediction(ANTS, margin=31.0), "B": Prediction(ANTS, margin=1.0)})
    cache = build_cache(["A", "B"], games, tips)
    best = search(cache, [[50, 50]], floor=3, restarts=2, seed=0)
    assert best.correct == 20
    assert best.weights["A"] > best.weights["B"]  # the margin tie-break, not luck


def test_search_is_repeatable_with_a_seed():
    games, tips = random_world(3)
    cache = build_cache(NAMES, games, tips)
    one = search(cache, [[25, 25, 25, 25]], floor=3, restarts=5, seed=11)
    two = search(cache, [[25, 25, 25, 25]], floor=3, restarts=5, seed=11)
    assert one == two


def test_search_never_does_worse_than_its_starting_point():
    games, tips = random_world(4)
    cache = build_cache(NAMES, games, tips)
    start = {"A": 70, "B": 10, "C": 10, "D": 10}
    best = search(cache, [list(start.values())], floor=3, restarts=0, seed=0)
    assert best.correct >= score(cache, start).correct


def test_retune_checks_on_held_out_seasons():
    games, tips = random_world(5, years=(2023, 2024, 2025))
    cache = build_cache(NAMES, games, tips)
    out = retune(cache, {"A": 40, "B": 20, "C": 20, "D": 20}, restarts=2)
    assert out.years == [2023, 2024, 2025]
    assert [c.label for c in out.checks] == ["Retuned", "Current weights", "Equal weights"]
    assert all(c.tipped == out.best.tipped for c in out.checks)  # every game, held out once
    assert out.best.correct >= out.current.correct or out.best.weights != out.current.weights


def test_retune_with_one_season_has_no_held_out_check():
    games, tips = random_world(6, years=(2025,))
    cache = build_cache(NAMES, games, tips)
    assert retune(cache, {"A": 25, "B": 25, "C": 25, "D": 25}, restarts=1).checks == []


def test_collect_runs_the_real_engines(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    with conn:
        store(
            conn,
            season(2025, [(ANTS, BEES, 100, 60), (CATS, DOGS, 70, 90)])
            + season(2026, [(BEES, ANTS, 80, 90)]),
        )
    cache = collect(conn)
    assert cache.games == 3
    assert "Margin Rating" in cache.names and "Break" in cache.names
    conn.close()


# --- awful retune --------------------------------------------------------------

runner = CliRunner()


@pytest.fixture
def seasons_db(tmp_path):
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    results = [
        (ANTS, BEES, 100, 60),
        (CATS, DOGS, 70, 90),
        (BEES, CATS, 80, 85),
        (DOGS, ANTS, 60, 110),
        (ANTS, CATS, 95, 70),
        (BEES, DOGS, 75, 75),
    ]
    with conn:
        store(conn, season(2024, results) + season(2025, results) + season(2026, results))
    conn.close()
    return path


def retune_cli(path, *extra):
    return runner.invoke(
        app, ["--db", str(path), "retune", "--restarts", "1", *extra], env={"COLUMNS": "120"}
    )


def test_retune_reports_but_saves_nothing_by_default(seasons_db):
    result = retune_cli(seasons_db)
    assert result.exit_code == 0, result.output
    assert "Retune" in result.output and "Best weights" in result.output
    assert "Held-out seasons" in result.output
    assert "Nothing saved" in result.output and "awful retune --apply" in result.output
    conn = db.connect(seasons_db)
    assert db.engine_weights(conn) == {}
    conn.close()


def test_retune_prints_the_seed_it_used(seasons_db):
    assert "seed 0" in retune_cli(seasons_db).output  # the default
    assert "--seed 7" in retune_cli(seasons_db, "--seed", "7").output


def test_retune_apply_saves_weights_that_total_100(seasons_db):
    result = retune_cli(seasons_db, "--apply", "--min", "5")
    assert result.exit_code == 0, result.output
    assert "Saved as your consensus weights" in result.output
    conn = db.connect(seasons_db)
    weights = db.engine_weights(conn)
    conn.close()
    assert sum(weights.values()) == pytest.approx(100)
    assert min(weights.values()) >= 5


def test_retune_needs_games_to_tune_on(tmp_path):
    path = tmp_path / "awful.db"
    db.connect(path).close()
    result = retune_cli(path)
    assert result.exit_code == 1
    assert "No completed games" in result.output


def test_retune_help_lists_its_options():
    out = runner.invoke(app, ["retune", "-h"]).output
    for option in ("--min", "--restarts", "--seed", "--apply"):
        assert option in out


def test_scoring_matches_the_consensus_when_only_weightless_engines_tip():
    games, tips = random_world(7)
    cache = build_cache(NAMES, games, tips)
    weights = {"A": 100.0, "B": 0.0, "C": 0.0, "D": 0.0}
    assert any(row and "A" not in row for row in tips)  # so it matters
    expected = reference(games, tips, weights)
    result = score(cache, weights)
    assert (result.tipped, result.correct) == (expected.tips, expected.correct)
    assert result.margin_error == pytest.approx(expected.mean_margin_error)
