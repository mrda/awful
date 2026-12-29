# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from dataclasses import replace
from datetime import UTC, datetime

from builders import ANTS, BEES, CATS, DOGS, TEAMS, game, known

from awful.engines import Prediction
from awful.roundinfo import (
    day_label,
    display_name,
    round_info,
    status,
    time_label,
)
from awful.rounds import Round


def on(g, when):
    """The same game, starting at `when` (UTC)."""
    return replace(g, start=when)


def info(games, predictions=None, engine_names=None, weights=None, off_season=False):
    rnd = Round(2026, 1, "Round 1", games, off_season)
    return round_info(rnd, {t.id: t for t in TEAMS}, predictions, engine_names, weights)


def tally_by_name(round_info_value):
    return {entry.name: entry for entry in round_info_value.tally}


# Teams without a game in the round


def test_resting_teams_are_those_with_a_season_game_but_none_this_round():
    season = [
        game(2026, 1, ANTS, BEES),
        game(2026, 1, CATS, DOGS),
        game(2026, 2, ANTS, CATS),
    ]
    rnd = Round(2026, 2, "Round 2", [season[2]], False)
    result = round_info(rnd, {t.id: t for t in TEAMS}, None, None, None, season_games=season)
    names = {t.id: t.name for t in TEAMS}
    assert [t.name for t in result.resting] == [names[BEES], names[DOGS]]


def test_resting_is_empty_without_season_games_or_in_finals():
    assert info([game(2026, 2, ANTS, CATS)]).resting == []
    final = replace(game(2026, 2, ANTS, CATS), is_final=1)
    season = [game(2026, 1, BEES, DOGS), final]
    assert (
        round_info(
            Round(2026, 2, "Finals", [final], False),
            {t.id: t for t in TEAMS},
            None,
            None,
            None,
            season_games=season,
        ).resting
        == []
    )


# Display names and labels


def test_display_name_shortens_greater_western_sydney():
    assert display_name("Greater Western Sydney") == "GWS Giants"
    assert display_name("Ants") == "Ants"


def test_day_label_is_the_venue_date():
    # 10:00 UTC on Saturday 7 March 2026 is still Saturday in Adelaide.
    g = on(game(2026, 1, ANTS, BEES), datetime(2026, 3, 7, 10, tzinfo=UTC))
    g = replace(g, venue="Adelaide Oval")
    assert day_label(g) == "Sat 7 Mar"


def test_time_label_in_venue_local_zone():
    # 10:00 UTC on 7 March is 8:30pm in Adelaide (ACDT) and 6pm in Perth (AWST).
    start = datetime(2026, 3, 7, 10, tzinfo=UTC)
    adelaide = replace(game(2026, 1, ANTS, BEES), start=start, venue="Adelaide Oval")
    perth = replace(game(2026, 1, ANTS, BEES), start=start, venue="Perth Stadium")
    assert time_label(adelaide) == "8:30pm ACDT"
    assert time_label(perth) == "6pm AWST"


# Status


def test_upcoming_game_status():
    assert status(game(2026, 1, ANTS, BEES)) == "upcoming"


def test_live_game_status():
    g = replace(game(2026, 1, ANTS, BEES, 40, 35), complete=55)
    assert status(g) == "live"


def test_played_game_status():
    assert status(game(2026, 1, ANTS, BEES, 100, 80)) == "played"


def test_upcoming_tip_is_not_yet_correct():
    g = game(2026, 1, ANTS, BEES)
    preds = {g.id: {"Alpha": Prediction(ANTS)}}
    tip = known(info([g], preds, ["Alpha"]).games[0].engines[0].tip)
    assert known(tip.winner).id == ANTS and tip.correct is None


# Winner, margin and draws


def test_winner_and_margin_for_played_game():
    g = game(2026, 1, ANTS, BEES, 100, 80)
    gi = info([g]).games[0]
    assert known(gi.winner).id == ANTS
    assert gi.margin == 20
    assert gi.is_draw is False


def test_draw_has_no_winner():
    g = game(2026, 1, ANTS, BEES, 70, 70)
    gi = info([g]).games[0]
    assert gi.winner is None
    assert gi.is_draw is True


# Consensus


def test_consensus_follows_heavier_engine_and_reports_its_share():
    g = game(2026, 1, ANTS, BEES)
    preds = {g.id: {"Alpha": Prediction(ANTS), "Beta": Prediction(BEES)}}
    gi = info([g], preds, ["Alpha", "Beta"], {"Alpha": 60, "Beta": 40}).games[0]
    combined = known(gi.consensus)
    assert known(combined.winner).id == ANTS
    assert combined.share == 0.6


def test_single_engine_consensus_has_no_share():
    g = game(2026, 1, ANTS, BEES)
    preds = {g.id: {"Alpha": Prediction(ANTS)}}
    gi = info([g], preds, ["Alpha"]).games[0]
    assert gi.consensus is not None
    assert gi.consensus.share is None


# Engine lines


def test_engine_lines_heaviest_weight_first():
    g = game(2026, 1, ANTS, BEES)
    preds = {g.id: {"Slow": Prediction(BEES), "Fast": Prediction(ANTS)}}
    gi = info([g], preds, ["Slow", "Fast"], {"Slow": 20, "Fast": 80}).games[0]
    assert [line.name for line in gi.engines] == ["Fast", "Slow"]
    assert gi.engines[0].weight == 80


def test_engine_lines_keep_input_order_without_weights():
    g = game(2026, 1, ANTS, BEES)
    preds = {g.id: {"Slow": Prediction(BEES), "Fast": Prediction(ANTS)}}
    gi = info([g], preds, ["Slow", "Fast"], None).games[0]
    assert [line.name for line in gi.engines] == ["Slow", "Fast"]


def test_abstaining_engine_has_no_tip():
    g = game(2026, 1, ANTS, BEES)
    preds = {g.id: {"Fast": Prediction(ANTS)}}
    gi = info([g], preds, ["Fast", "Slow"]).games[0]
    lines = {line.name: line for line in gi.engines}
    assert lines["Fast"].tip is not None
    assert lines["Slow"].tip is None


def test_game_without_predictions_has_no_engines_or_consensus():
    g = game(2026, 1, ANTS, BEES)
    gi = info([g], {}, ["Fast", "Slow"]).games[0]
    assert gi.engines == []
    assert gi.consensus is None


def test_engine_tip_records_correctness_and_margin():
    g = game(2026, 1, ANTS, BEES, 100, 80)
    preds = {g.id: {"Alpha": Prediction(BEES, margin=5)}}
    tip = known(info([g], preds, ["Alpha"]).games[0].engines[0].tip)
    assert known(tip.winner).id == BEES
    assert tip.margin == 5
    assert tip.correct is False


# Tally


def tally_round():
    """Two played games, a draw and one unplayed game, tipped by three engines.

    Alpha (60%) is right every time, Beta (40%) only on the draw, and Gamma tips only the
    unplayed game. Consensus follows Alpha.
    """
    g1 = game(2026, 1, ANTS, BEES, 100, 80)  # ANTS win
    g2 = game(2026, 1, CATS, DOGS, 60, 90)  # DOGS win
    g3 = game(2026, 1, ANTS, CATS, 70, 70)  # draw
    g4 = game(2026, 1, BEES, DOGS)  # unplayed
    preds = {
        g1.id: {"Alpha": Prediction(ANTS), "Beta": Prediction(BEES)},
        g2.id: {"Alpha": Prediction(DOGS), "Beta": Prediction(CATS)},
        g3.id: {"Alpha": Prediction(ANTS), "Beta": Prediction(ANTS)},
        g4.id: {"Alpha": Prediction(BEES), "Beta": Prediction(DOGS), "Gamma": Prediction(BEES)},
    }
    names = ["Alpha", "Beta", "Gamma"]
    return info([g1, g2, g3, g4], preds, names, {"Alpha": 60, "Beta": 40})


def test_tally_counts_played_games_only():
    tally = tally_by_name(tally_round())
    assert tally["Alpha"].tipped == 3
    assert tally["Beta"].tipped == 3
    assert tally["Consensus"].tipped == 3


def test_tally_counts_draws_as_correct():
    tally = tally_by_name(tally_round())
    assert tally["Beta"].correct == 1  # right only on the draw
    assert tally["Alpha"].correct == 3


def test_tally_best_marks_highest_ratio():
    tally = tally_by_name(tally_round())
    assert tally["Consensus"].best is True
    assert tally["Alpha"].best is True
    assert tally["Beta"].best is False


def test_tally_drops_engines_with_nothing_tipped():
    assert "Gamma" not in tally_by_name(tally_round())


def test_tally_is_empty_when_no_engine_tipped_anything():
    g = game(2026, 1, ANTS, BEES, 100, 80)
    assert info([g], {g.id: {}}, ["Alpha"]).tally == []


# Round-level fields


def test_span_within_one_month():
    # Fri 23 April 2021 to Sun 25 April 2021.
    games = [
        on(game(2021, 4, ANTS, BEES), datetime(2021, 4, 23, 10, tzinfo=UTC)),
        on(game(2021, 4, CATS, DOGS), datetime(2021, 4, 25, 10, tzinfo=UTC)),
    ]
    assert info(games).span == "Fri 23 – Sun 25 Apr"


def test_span_across_months():
    # Fri 23 April 2021 to Sun 2 May 2021.
    games = [
        on(game(2021, 4, ANTS, BEES), datetime(2021, 4, 23, 10, tzinfo=UTC)),
        on(game(2021, 4, CATS, DOGS), datetime(2021, 5, 2, 10, tzinfo=UTC)),
    ]
    assert info(games).span == "Fri 23 Apr – Sun 2 May"


def test_played_and_total_count_games():
    games = [game(2026, 1, ANTS, BEES, 100, 80), game(2026, 1, CATS, DOGS)]
    ri = info(games)
    assert ri.played == 1
    assert ri.total == 2


def test_off_season_is_passed_through():
    assert info([game(2026, 1, ANTS, BEES)], off_season=True).off_season is True
    assert info([game(2026, 1, ANTS, BEES)]).off_season is False


def test_a_round_on_one_day_shows_its_date_once():
    games = [game(2026, 1, ANTS, BEES), game(2026, 1, CATS, DOGS)]
    assert info(games).span == "Sun 8 Mar"
