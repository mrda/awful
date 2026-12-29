# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import random

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store

from awful import db, walkforward
from awful.engines import Engine, Prediction, consensus
from awful.evaluation import CONSENSUS, WALK_FORWARD, Score, evaluate
from awful.retune import build_cache, retune, score

NAMES = ["A", "B", "C"]
YEARS = (2021, 2022, 2023, 2024, 2025)


def random_world(seed, games_per_year=24, years=YEARS):
    """Random games and engine tips; engine A is right far more often in later seasons."""
    rng = random.Random(seed)
    games, tips = [], []
    for year in years:
        for i in range(games_per_year):
            home, away = rng.sample([ANTS, BEES, CATS, DOGS], 2)
            hs, as_ = rng.choice([(90, 60), (60, 90), (70, 70)])
            g = game(year, i + 1, home, away, hs, as_)
            games.append(g)
            winner = g.winner_id or home
            loser = away if winner == home else home
            row = {}
            for name in NAMES:
                good = 0.8 if (name == "A") == (year >= 2023) else 0.45
                pick = winner if rng.random() < good else loser
                row[name] = Prediction(pick, margin=float(rng.randint(1, 30)))
            tips.append(row)
    return games, tips


def test_scored_years_skip_the_warm_up():
    assert walkforward.scored_years([2025, 2021, 2023, 2022, 2024, 2023]) == [2023, 2024, 2025]
    assert walkforward.scored_years([2025, 2024]) == []


def test_never_tunes_on_the_season_it_scores(monkeypatch):
    games, tips = random_world(1)
    cache = build_cache(NAMES, games, tips)
    trained_on: dict[int, set[int]] = {}
    real_search = walkforward.search

    def spy(train, starts, **kwargs):
        found = real_search(train, starts, **kwargs)
        trained_on[kwargs["seed"]] = {int(y) for y in train.years}
        return found

    monkeypatch.setattr(walkforward, "search", spy)
    tuned = walkforward.tune_by_season(cache, restarts=2)
    assert sorted(tuned) == [2023, 2024, 2025]
    for year in tuned:
        assert trained_on[year] == {y for y in YEARS if y < year}


def test_check_scores_each_season_with_its_own_weights():
    games, tips = random_world(2)
    cache = build_cache(NAMES, games, tips)
    current = {"A": 10.0, "B": 45.0, "C": 45.0}
    tuned = walkforward.tune_by_season(cache, restarts=2)
    rows = {row.label: row for row in walkforward.check(cache, current, tuned)}

    expected = Score()
    for g, row in zip(games, tips, strict=True):
        if g.year in tuned:
            expected.add(g, consensus(g.hteam_id, row, tuned[g.year]))
    assert rows["Retuned"].tipped == expected.tips
    assert rows["Retuned"].correct == expected.correct

    later = cache.subset(cache.years >= 2023)
    assert rows["Current weights"].correct == score(later, current).correct
    assert rows["Equal weights"].tipped == later.games


def test_retune_reports_walk_forward():
    games, tips = random_world(3)
    outcome = retune(build_cache(NAMES, games, tips), dict.fromkeys(NAMES, 1.0), restarts=2)
    assert outcome.walk_forward_years == [2023, 2024, 2025]
    assert [row.label for row in outcome.walk_forward] == [
        "Retuned",
        "Current weights",
        "Equal weights",
    ]


def test_retune_skips_walk_forward_with_two_seasons():
    games, tips = random_world(4, years=(2024, 2025))
    outcome = retune(build_cache(NAMES, games, tips), dict.fromkeys(NAMES, 1.0), restarts=2)
    assert outcome.walk_forward == []
    assert outcome.walk_forward_years == []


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


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    rng = random.Random(5)
    games = []
    for year in (2023, 2024, 2025, 2026):
        for rnd in range(1, 11):
            home, away = rng.sample([ANTS, BEES, CATS, DOGS], 2)
            games.append(game(year, rnd, home, away, *rng.choice([(90, 60), (60, 90)])))
    store(conn, games)
    yield conn
    conn.close()


def test_evaluate_adds_a_walk_forward_row(conn):
    engines = [Home(conn), Away(conn)]
    result = evaluate(conn, engines, {"Home": 50, "Away": 50}, walk_forward=True)
    assert result.names == [CONSENSUS, WALK_FORWARD, "Home", "Away"]
    assert result.walk_forward_seasons == [2026, 2025]
    for year in (2023, 2024):
        assert result.by_season[year][WALK_FORWARD].tips == 0
    for year in (2025, 2026):
        forward = result.by_season[year][WALK_FORWARD]
        assert forward.tips == 10
        # Two engines that always disagree: the season's tuned weights back one of them.
        assert forward.correct in (
            result.by_season[year]["Home"].correct,
            result.by_season[year]["Away"].correct,
        )
    assert result.overall[WALK_FORWARD].tips == 20


def test_walk_forward_ignores_engines_without_weight(conn):
    engines = [Home(conn), Away(conn)]
    result = evaluate(conn, engines, {"Home": 100, "Away": 0}, walk_forward=True)
    for year in (2025, 2026):
        forward = result.by_season[year][WALK_FORWARD]
        assert (forward.tips, forward.correct) == (10, result.by_season[year]["Home"].correct)


def test_walk_forward_uses_every_engine_when_none_has_weight(conn):
    engines = [Home(conn), Away(conn)]
    result = evaluate(conn, engines, {"Home": 0, "Away": 0}, walk_forward=True)
    assert result.overall[WALK_FORWARD].tips == 20


def test_evaluate_leaves_walk_forward_out_unless_asked(conn):
    result = evaluate(conn, [Home(conn)], {"Home": 100})
    assert WALK_FORWARD not in result.names
    assert result.walk_forward_seasons == []


@pytest.mark.parametrize("width", [60, 80, 120])
def test_engines_view_shows_walk_forward(conn, width):
    from rich.console import Console

    from awful.render import engines_view

    result = evaluate(conn, [Home(conn), Away(conn)], {"Home": 50, "Away": 50}, walk_forward=True)
    console = Console(width=width, record=True, color_system=None)
    console.print(engines_view(result, {"Home": 50, "Away": 50}, console))
    out = console.export_text()
    assert "Walk-forward" in out
    assert "tuned only on the seasons before it (2025–2026)" in " ".join(out.split())
    assert max(len(line.rstrip()) for line in out.splitlines()) <= width


def test_retune_view_shows_walk_forward():
    from rich.console import Console

    from awful.render import retune_view

    games, tips = random_world(6)
    outcome = retune(build_cache(NAMES, games, tips), dict.fromkeys(NAMES, 1.0), restarts=2)
    console = Console(width=80, record=True, color_system=None)
    console.print(retune_view(outcome))
    out = " ".join(console.export_text().split())
    assert "Walk-forward Correct Accuracy Margin error" in out
    assert "Seasons 2023–2025, each scored with weights tuned on the seasons before it." in out


def test_the_search_never_starts_from_todays_weights(monkeypatch):
    games, tips = random_world(3)
    starts = []
    real_search = walkforward.search

    def spy(train, begin, **kwargs):
        starts.append(begin)
        return real_search(train, begin, **kwargs)

    monkeypatch.setattr(walkforward, "search", spy)
    walkforward.tune_by_season(build_cache(NAMES, games, tips), restarts=0)
    assert starts and all(begin == [[1.0] * len(NAMES)] for begin in starts)
