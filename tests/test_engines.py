# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import dataclasses

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store

from awful import db
from awful.engines import (
    Engine,
    Matchup,
    Prediction,
    consensus,
    engine_classes,
    load_engines,
    predict_games,
)
from awful.engines import base as engines_base
from awful.engines.ladder import LadderEngine

NEWBIES = 5


def combine(home_id, tips, weights=None):
    """The consensus, which these tests expect there to be."""
    return known(consensus(home_id, tips, weights))


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    store(
        conn,
        [
            # 2025 final ladder: Dogs 1st (3 wins), Cats 2nd (2), Bees 3rd (1), Ants 4th.
            game(2025, 1, DOGS, ANTS, 100, 10),
            game(2025, 1, CATS, BEES, 90, 30),
            game(2025, 2, DOGS, BEES, 100, 50),
            game(2025, 2, CATS, ANTS, 80, 60),
            game(2025, 3, DOGS, CATS, 70, 60),
            game(2025, 3, BEES, ANTS, 70, 60),
            game(2025, 25, ANTS, DOGS, 100, 1, is_final=2),  # finals don't count
            # 2026: Ants win round 2, Bees lose it.
            game(2026, 0, ANTS, BEES, 50, 40),
            game(2026, 1, CATS, DOGS, 70, 60),
            game(2026, 2, ANTS, CATS, 100, 20),
            game(2026, 2, BEES, DOGS, 10, 90),
            game(2026, 3, BEES, ANTS),
            game(2026, 3, CATS, DOGS),
        ],
    )
    yield conn
    conn.close()


def tip(conn, year, rnd, home, away):
    matchup = Matchup(year, rnd, home, away, "M.C.G.", game(year, rnd, home, away).start)
    return LadderEngine(conn).predict(matchup).winner_id


def test_ladder_engine_is_registered_by_name():
    assert "Ladder" in [cls.name for cls in engine_classes()]
    assert LadderEngine.description


@pytest.mark.parametrize("rnd", [0, 1])
def test_first_rounds_use_last_seasons_final_ladder(conn, rnd):
    assert tip(conn, 2026, rnd, ANTS, DOGS) == DOGS
    assert tip(conn, 2026, rnd, BEES, ANTS) == BEES


def test_later_rounds_use_ladder_going_into_the_round(conn):
    # Going into round 2 (after rounds 0-1): Ants and Cats 1-0, Dogs and Bees 0-1.
    assert tip(conn, 2026, 2, BEES, CATS) == CATS
    # Going into round 3 (after rounds 0-2): Ants 2-0 top, Bees 0-2 bottom.
    assert tip(conn, 2026, 3, BEES, ANTS) == ANTS


def test_round_two_ignores_round_two_results(conn):
    # Going into round 2: Ants and Cats both 1-0, so level: the home team is tipped.
    # Ants beat Cats in round 2, but the tip must not see that.
    assert tip(conn, 2026, 2, CATS, ANTS) == CATS
    assert tip(conn, 2026, 3, CATS, ANTS) == ANTS


def test_positions_ignore_percentage(conn):
    # Going into round 2: Ants 1-0 (125%) and Cats 1-0 (116.7%) share 1st; Dogs 0-1
    # (85.7%) and Bees 0-1 (80%) share 3rd. Level teams go to the home team.
    matchup = Matchup(2026, 2, BEES, DOGS, "M.C.G.", game(2026, 2, BEES, DOGS).start)
    assert LadderEngine(conn).positions(matchup) == {ANTS: 1, CATS: 1, DOGS: 3, BEES: 3}
    assert tip(conn, 2026, 2, BEES, DOGS) == BEES
    assert tip(conn, 2026, 2, DOGS, BEES) == DOGS
    assert margin(conn, 2026, 2, BEES, DOGS) == 1


def test_team_without_previous_season_ranks_last(conn):
    assert tip(conn, 2026, 1, NEWBIES, ANTS) == ANTS
    assert tip(conn, 2026, 1, ANTS, NEWBIES) == ANTS


def test_ties_go_to_home_team(conn):
    # Neither team has a 2030 ladder position.
    assert tip(conn, 2031, 1, CATS, DOGS) == CATS


def test_predict_games_skips_undecided_finals(conn):
    engines = load_engines(conn)
    decided = game(2026, 3, BEES, ANTS)
    undecided = dataclasses.replace(game(2026, 25, ANTS, BEES), hteam_id=None, ateam_id=None)
    tips = predict_games(engines, [decided, undecided])
    assert set(tips) == {decided.id}
    # Every engine tips except those that abstain: Travel (neither team is local), Break
    # (both teams are on their first game of the season, so equally rested) and Tipping
    # Odds (no odds have been fetched).
    abstain = {"Travel", "Break", "Tipping Odds"}
    assert set(tips[decided.id]) == {cls.name for cls in engine_classes()} - abstain


def test_matchup_requires_teams():
    with pytest.raises(ValueError):
        Matchup.from_game(dataclasses.replace(game(2026, 25, ANTS, BEES), hteam_id=None))


def test_prediction_correctness():
    tip_ants = Prediction(ANTS)
    assert tip_ants.is_correct(game(2026, 1, ANTS, BEES, 90, 80)) is True
    assert tip_ants.is_correct(game(2026, 1, ANTS, BEES, 80, 90)) is False
    assert tip_ants.is_correct(game(2026, 1, ANTS, BEES, 80, 80)) is True  # draws count
    assert tip_ants.is_correct(game(2026, 1, ANTS, BEES)) is None


def test_engine_names_must_be_unique(monkeypatch):
    monkeypatch.setattr(engines_base, "_REGISTRY", dict(engines_base._REGISTRY))

    class Copycat(Engine):
        name = "ladder"
        description = ""

        def predict(self, matchup):
            return Prediction(matchup.home_id)

    with pytest.raises(ValueError, match="already registered"):
        engines_base.register(Copycat)


def test_engines_must_have_a_name(monkeypatch):
    monkeypatch.setattr(engines_base, "_REGISTRY", dict(engines_base._REGISTRY))

    class Nameless(Engine):
        description = ""

        def predict(self, matchup):
            return Prediction(matchup.home_id)

    with pytest.raises(ValueError, match="must define a name"):
        engines_base.register(Nameless)


def margin(conn, year, rnd, home, away):
    matchup = Matchup(year, rnd, home, away, "M.C.G.", game(year, rnd, home, away).start)
    return LadderEngine(conn).predict(matchup).margin


def test_early_rounds_margin_per_position(conn):
    from awful.engines.ladder import EARLY_POINTS_PER_POSITION

    # Going into round 3: Ants 1st, Bees 4th.
    assert margin(conn, 2026, 3, BEES, ANTS) == pytest.approx(3 * EARLY_POINTS_PER_POSITION)


@pytest.mark.parametrize("rnd", [0, 1])
def test_first_round_margin_per_position(conn, rnd):
    from awful.engines.ladder import FIRST_ROUNDS_POINTS_PER_POSITION

    # 2025 final ladder: Dogs 1st, Ants 4th.
    expected = 3 * FIRST_ROUNDS_POINTS_PER_POSITION
    assert margin(conn, 2026, rnd, ANTS, DOGS) == pytest.approx(expected)


def test_new_team_margin_counts_it_as_last(conn):
    # 2025 ladder has 4 teams; a new team is treated as 5th. Ants were 4th.
    assert margin(conn, 2026, 1, NEWBIES, ANTS) == 1


def test_no_margin_when_neither_team_ranked(conn):
    assert margin(conn, 2031, 1, CATS, DOGS) is None


# --- consensus (SPEC R18) ---------------------------------------------------


def hybrid(average_home_margin):
    """The consensus margin for the home team from the engines' weighted average."""
    from awful.engines.base import HOME_ADJUSTMENT, MARGIN_SCALE

    return HOME_ADJUSTMENT + MARGIN_SCALE * average_home_margin


def test_consensus_majority_with_disagreeing_margin():
    combined = combine(
        ANTS,
        {
            "a": Prediction(BEES, margin=10),
            "b": Prediction(BEES, margin=20),
            "c": Prediction(ANTS, margin=50),
        },
    )
    # The vote picks Bees, but the margins on average favour Ants (+50 against -30), so
    # the tip stands by the smallest margin.
    assert hybrid((50 - 30) / 3) > 0
    assert (combined.winner_id, combined.margin) == (BEES, 1)
    assert combined.support == pytest.approx(2 / 3) and combined.engines == 3


def test_consensus_margin_counts_engines_without_one_as_zero():
    combined = combine(ANTS, {"a": Prediction(BEES, margin=12), "b": Prediction(BEES)})
    assert combined.winner_id == BEES
    assert combined.margin == pytest.approx(-hybrid(-12 / 2))


def test_consensus_without_any_margins():
    combined = combine(ANTS, {"a": Prediction(BEES)})
    assert (combined.winner_id, combined.margin) == (BEES, None)


def test_consensus_even_split_goes_to_larger_margin():
    combined = combine(ANTS, {"a": Prediction(ANTS, margin=5), "b": Prediction(BEES, margin=9)})
    assert combined.winner_id == BEES


def test_consensus_even_split_without_margins_goes_home():
    assert combine(BEES, {"a": Prediction(ANTS), "b": Prediction(BEES)}).winner_id == BEES
    assert combine(ANTS, {"a": Prediction(ANTS), "b": Prediction(BEES)}).winner_id == ANTS


def test_consensus_weights_decide_winner_and_support():
    tips = {"Ladder": Prediction(ANTS, margin=10), "Home Ground": Prediction(BEES, margin=8)}
    combined = combine(ANTS, tips, {"Ladder": 60, "Home Ground": 40})
    assert (combined.winner_id, combined.support) == (ANTS, 0.6)
    assert combined.margin == pytest.approx(hybrid((60 * 10 - 40 * 8) / 100))
    flipped = combine(ANTS, tips, {"Ladder": 30, "Home Ground": 70})
    assert (flipped.winner_id, flipped.support) == (BEES, 0.7)
    assert flipped.margin == pytest.approx(-hybrid((30 * 10 - 70 * 8) / 100))


def test_consensus_margin_scales_the_weighted_average():
    tips = {"a": Prediction(ANTS, margin=10), "b": Prediction(ANTS, margin=20)}
    assert combine(ANTS, tips, {"a": 75, "b": 25}).margin == pytest.approx(hybrid(12.5))
    # From the away team's side the home adjustment works against it.
    assert combine(BEES, tips, {"a": 75, "b": 25}).margin == pytest.approx(-hybrid(-12.5))


def test_consensus_margin_divides_by_every_engines_weight():
    # Engines that abstain still count in the total, as if predicting a margin of 0.
    tips = {"a": Prediction(ANTS, margin=10)}
    assert combine(ANTS, tips, {"a": 50, "b": 50}).margin == pytest.approx(hybrid(5))


def test_consensus_even_weight_split_uses_margin_then_home():
    tips = {"a": Prediction(ANTS, margin=5), "b": Prediction(BEES, margin=9)}
    assert combine(ANTS, tips, {"a": 50, "b": 50}).winner_id == BEES
    level = {"a": Prediction(ANTS), "b": Prediction(BEES)}
    assert combine(BEES, level, {"a": 50, "b": 50}).winner_id == BEES


def test_zero_weight_engine_does_not_count():
    tips = {"a": Prediction(ANTS, margin=50), "b": Prediction(BEES, margin=5)}
    combined = combine(ANTS, tips, {"a": 0, "b": 100})
    assert (combined.winner_id, combined.support) == (BEES, 1.0)
    assert combined.margin == pytest.approx(-hybrid(-5))


def test_all_zero_weights_fall_back_to_equal():
    tips = {"a": Prediction(ANTS), "b": Prediction(ANTS), "c": Prediction(BEES)}
    assert combine(BEES, tips, {"a": 0, "b": 0, "c": 0}).winner_id == ANTS


def test_default_weights(conn):
    from awful.engines import consensus_weights

    defaults = {
        "Ladder": 3,
        "Home Ground": 10,
        "Streak": 10,
        "Head to Head": 10,
        "Break": 8,
        "Travel": 9,
        "Elo": 12,
        "Margin Rating": 25,
        "Form": 6,
        "Percentage": 7,
        "Ground Advantage": 0,
        "Scoring Shots": 0,
    }  # no Tipping Odds: this database has no odds
    assert consensus_weights(conn) == defaults
    db.set_engine_weights(conn, {"Ladder": 70, "Home Ground": 30, "Retired engine": 5})
    # Streak has no stored weight, so it keeps its default.
    assert consensus_weights(conn) == defaults | {"Ladder": 70, "Home Ground": 30}


def test_find_engine_ignores_case():
    from awful.engines import find_engine

    assert known(find_engine("home ground")).name == "Home Ground"
    assert find_engine("nope") is None


def test_consensus_of_nothing():
    assert consensus(ANTS, {}) is None


def test_consensus_correctness():
    combined = combine(ANTS, {"a": Prediction(ANTS)})
    assert combined.is_correct(game(2026, 1, ANTS, BEES, 90, 80)) is True


def test_consensus_margin_with_only_weightless_engines_is_an_equal_vote():
    tips = {"a": Prediction(ANTS, margin=30), "b": Prediction(ANTS, margin=30)}
    combined = combine(ANTS, tips, {"a": 0, "b": 0, "Travel": 100})
    assert combined.margin == pytest.approx(combine(ANTS, tips).margin)
