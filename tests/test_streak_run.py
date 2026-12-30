# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Streak's running total and free hits (SPEC R54)."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from rich.console import Console
from test_odds import sheet_row, spreadsheet

from awful import db, odds
from awful.engines import Consensus
from awful.render import streak_view
from awful.rounds import get_round
from awful.streak import streak
from awful.streak_run import USUAL_MINUTES, game_minutes, games_needed, streak_run
from awful.web import api


def played(rnd, right, day=0):
    """A played game: awful always tips the home team, so it wins if `right`."""
    return game(2026, rnd, ANTS, BEES, *((90, 60) if right else (60, 90)), day=day)


def run(games, sure=()):
    """Replay `games`, awful tipping every home team: certain of those in `sure`."""
    ids = {g.id for g in sure}
    return streak_run(
        games,
        lambda g: Consensus(ANTS, support=1.0 if g.id in ids else 0.6, engines=5),
        None,
    )


def test_a_season_opens_with_a_free_hit_then_only_safe_games_count():
    first, unsure, safe = played(1, True), played(1, False, day=1), played(2, True)
    result = run([first, unsure, safe], sure=[safe])
    assert result.free_hits == {first.id}
    assert [result.totals[g.id] for g in (first, unsure, safe)] == [1, 1, 2]
    assert (result.total, result.best) == (2, 2)


def test_a_wrong_tip_resets_and_makes_the_next_game_a_free_hit():
    games = [played(1, True), played(2, True), played(3, False), played(4, True), played(5, True)]
    result = run(games, sure=games[:3])
    assert [result.totals[g.id] for g in games] == [1, 2, 0, 1, 1]
    assert result.free_hits == {games[0].id, games[3].id}
    assert (result.total, result.best) == (1, 2)


def test_free_hits_go_on_until_one_is_right():
    games = [played(1, False), played(2, False), played(3, True), played(4, True)]
    result = run(games)
    assert result.free_hits == {g.id for g in games[:3]}
    assert (result.total, result.best) == (1, 1)


def at(day_game, **after):
    """The same game, starting `after` the usual time."""
    return replace(day_game, start=day_game.start + timedelta(**after))


def test_a_free_hit_waits_for_the_final_siren():
    lost = played(1, False)
    during = at(played(1, True), minutes=USUAL_MINUTES - 1)
    after = at(played(1, True), minutes=USUAL_MINUTES)
    result = run([lost, during, after])
    assert result.free_hits == {lost.id, after.id}
    assert [result.totals[g.id] for g in (lost, during, after)] == [0, 0, 1]


def test_a_safe_game_already_under_way_still_counts():
    lost = played(1, False)
    during, after = at(played(1, True), hours=1), at(played(1, True), hours=4)
    result = run([lost, during, after], sure=[during])
    assert result.free_hits == {lost.id}  # it's one in a row by the time `after` starts
    assert result.total == 1


def test_the_siren_is_when_squiggle_stamped_the_game():
    bounce = datetime(2026, 7, 4, 6, 0, tzinfo=UTC)  # 4pm in Melbourne
    one = replace(played(1, True), start=bounce)
    assert game_minutes(replace(one, updated="2026-07-04 18:31:10")) == 151
    # Stamped again days later, or not at all: as long as most games take.
    assert game_minutes(replace(one, updated="2026-07-09 10:00:00")) == USUAL_MINUTES
    assert game_minutes(one) == USUAL_MINUTES


def test_a_draw_counts_as_right():
    assert run([game(2026, 1, ANTS, BEES, 70, 70)]).total == 1


def test_only_the_next_game_to_come_is_a_free_hit():
    lost, following, later = played(1, False), game(2026, 2, ANTS, CATS), game(2026, 3, ANTS, DOGS)
    result = run([lost, following, later])
    assert result.free_hits == {lost.id, following.id}
    assert result.total == 0


def test_no_free_hit_to_come_while_a_streak_is_running():
    won, following = played(1, True), game(2026, 2, ANTS, CATS)
    assert run([won, following]).free_hits == {won.id}


def test_the_total_as_of_a_round():
    one, two, three = played(1, True), played(2, True), played(3, False)
    to_come = game(2026, 4, ANTS, BEES)
    result = run([one, two, three, to_come], sure=[two, three])
    assert result.as_of([one]) == 1
    assert result.as_of([two, to_come]) == 2  # part way through
    assert result.as_of([to_come]) == 0  # not started: as things stand
    assert run([]).as_of([to_come]) == 0  # a new season


def test_games_needed_leaves_out_finals_and_later_rounds():
    one, two, final = played(1, True), played(2, True), game(2026, 30, ANTS, BEES, is_final=1)
    three = game(2026, 3, ANTS, BEES)
    season = [one, two, three, final]
    assert games_needed(season, [one]) == [one]
    assert games_needed(season, [three]) == [one, two, three]


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "awful.db")
    with connection:
        store(
            connection,
            [
                game(2026, 1, ANTS, BEES, 90, 60),
                game(2026, 1, CATS, DOGS, 90, 60, day=1),
                game(2026, 2, ANTS, CATS),
                game(2026, 2, BEES, DOGS, day=1),
                game(2027, 1, ANTS, BEES),
                game(2027, 1, CATS, DOGS, day=1),
            ],
        )
    yield connection
    connection.close()


def test_the_command_and_the_page_agree(conn):
    for year, number in ((2026, 1), (2026, 2), (2027, 1)):
        shown = streak(conn, known(get_round(conn, year, number)))
        served = api.round_detail(conn, year, number)["streak"]
        assert served["total"] == shown.total
        assert served["free_hits"] == [s.info.game.id for s in shown.games if s.free_hit]


def test_the_command_shows_the_total_and_marks_the_free_hit(conn):
    result = streak(conn, known(get_round(conn, 2027, 1)))
    assert result.total == 0
    assert [s.free_hit for s in result.games][0] is True
    console = Console(width=100)
    with console.capture() as capture:
        console.print(streak_view(result, console))
    assert "Current streak: 0" in capture.get()
    assert "free hit" in capture.get().split("Games awful is")[0]


def test_a_free_hit_is_listed_even_without_odds_for_the_round(conn, tmp_path):
    game_db = tmp_path / "awful.db"
    first = db.season_games(conn, 2026)[0]
    with (
        closing(odds.connect(odds.historical_db_path(game_db))) as past,
        odds.read_games(game_db) as read,
    ):
        odds.import_history(past, read, spreadsheet([sheet_row(first, "Ants", "Bees")]))
    result = streak(conn, known(get_round(conn, 2027, 1)))
    assert result.with_odds and result.odds_missing
    assert [(s.free_hit, s.odds) for s in result.games] == [(True, None)]
    console = Console(width=100)
    with console.capture() as capture:
        console.print(streak_view(result, console))
    table = capture.get().split("Games awful is")[0]
    assert "No betting odds for this round yet" in table and "free hit" in table
