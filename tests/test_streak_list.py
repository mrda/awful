# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from contextlib import closing
from datetime import timedelta

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from test_odds import event, sheet_row, spreadsheet
from typer.testing import CliRunner

from awful import db, odds
from awful.cli import app
from awful.rounds import get_round
from awful.streak import (
    SOON,
    STALE,
    odds_out_of_date,
    odds_timing,
    shown_percent,
    streak,
)
from awful.streak_run import _short

runner = CliRunner()
NAMES = {ANTS: "Ants", BEES: "Bees", CATS: "Cats", DOGS: "Dogs"}


@pytest.fixture
def game_db(tmp_path):
    return tmp_path / "awful.db"


@pytest.fixture
def conn(game_db):
    conn = db.connect(game_db)
    yield conn
    conn.close()


def season():
    """Ants thrash everyone at home for three rounds; round 4 is to come."""
    played = [
        game(2026, 1, ANTS, BEES, 150, 40),
        game(2026, 1, CATS, DOGS, 80, 70),
        game(2026, 2, ANTS, CATS, 140, 50),
        game(2026, 2, BEES, DOGS, 60, 90),
        game(2026, 3, ANTS, DOGS, 160, 30),
        game(2026, 3, CATS, BEES, 70, 75),
    ]
    upcoming = [game(2026, 4, ANTS, BEES), game(2026, 4, CATS, DOGS)]
    return played, upcoming


def test_shown_percent_rounds_halves_up():
    assert shown_percent(0.995) == 100
    assert shown_percent(0.8949) == 89
    assert shown_percent(0.895) == 90
    assert shown_percent(None) == 0


def test_without_odds_only_games_awful_is_100_percent_sure_of(conn):
    played, upcoming = season()
    store(conn, played + upcoming)
    result = streak(conn, known(get_round(conn, 2026, 4)))
    assert result.with_odds is False
    assert all(s.odds is None and s.sure == 100 for s in result.games)
    # Every game left out is one awful isn't 100% sure of.
    listed = {s.info.game.id for s in result.games}
    assert listed <= {g.id for g in upcoming}


def test_with_odds_needs_90_percent_and_a_short_favourite(conn, game_db):
    played, upcoming = season()
    store(conn, played + upcoming)
    conn.commit()
    ants_bees, cats_dogs = upcoming
    with (
        closing_conn(odds.historical_db_path(game_db)) as past,
        odds.read_games(game_db) as read,
    ):
        odds.import_history(past, read, spreadsheet([sheet_row(played[0], "Ants", "Bees")]))
    with closing_conn(odds.odds_db_path(game_db)) as live, odds.read_games(game_db) as read:
        odds.store_live(
            live,
            read,
            [
                event(ants_bees, books=((1.10, 7.00, -45.5),)),  # short: listed if awful agrees
                event(cats_dogs, "Cats", "Dogs", books=((1.80, 2.00, -2.5),)),  # too long
            ],
            now=ants_bees.start - timedelta(days=2),
        )
    result = streak(conn, known(get_round(conn, 2026, 4)))
    assert result.with_odds is True
    ids = {s.info.game.id: s for s in result.games}
    assert cats_dogs.id not in ids
    ants = ids[ants_bees.id]
    assert ants.sure >= 90 and ants.winner_id == ANTS
    prices = known(ants.odds)
    assert (prices.home_price, prices.away_price) == (1.10, 7.00)


def closing_conn(path):
    return closing(odds.connect(path))


def test_cli_streak_names_the_round_and_its_rule(conn, game_db):
    played, upcoming = season()
    store(conn, played + upcoming)
    conn.commit()
    result = runner.invoke(app, ["--db", str(game_db), "streak", "2026", "4"])
    assert result.exit_code == 0, result.output
    assert "2026 · Round 4 · Streak" in result.output
    assert "100% sure" in result.output  # no odds: the 100% rule


def test_cli_streak_reports_a_missing_round(game_db, conn):
    played, upcoming = season()
    store(conn, played + upcoming)
    conn.commit()
    result = runner.invoke(app, ["--db", str(game_db), "streak", "2026", "9"])
    assert result.exit_code == 1
    assert "No 2026 round 9" in result.output


def test_help_lists_streak():
    assert "streak" in runner.invoke(app, ["--help"]).output


def live_odds(game_db, games, now):
    """Snapshot odds for `games` into odds.db, fetched at `now`."""
    with closing_conn(odds.odds_db_path(game_db)) as live, odds.read_games(game_db) as read:
        events = [event(g, NAMES[g.hteam_id], NAMES[g.ateam_id]) for g in games]
        odds.store_live(live, read, events, now=now)


@pytest.fixture
def round4(conn):
    played, upcoming = season()
    store(conn, played + upcoming)
    conn.commit()
    return known(get_round(conn, 2026, 4)), upcoming


def test_no_update_prompt_without_odds_db(conn, round4):
    rnd, upcoming = round4
    assert not odds_out_of_date(conn, rnd, now=upcoming[0].start - timedelta(days=1))


def test_no_update_prompt_when_odds_are_fresh_for_every_game(conn, game_db, round4):
    rnd, upcoming = round4
    now = upcoming[0].start - timedelta(days=1)
    live_odds(game_db, upcoming, now - timedelta(hours=2))
    assert not odds_out_of_date(conn, rnd, now=now)


def test_update_prompt_when_odds_are_a_day_old(conn, game_db, round4):
    rnd, upcoming = round4
    now = upcoming[0].start - timedelta(days=1)
    live_odds(game_db, upcoming, now - STALE - timedelta(minutes=1))
    assert odds_out_of_date(conn, rnd, now=now)


def test_update_prompt_when_a_game_has_no_odds(conn, game_db, round4):
    rnd, upcoming = round4
    now = upcoming[0].start - timedelta(days=1)
    live_odds(game_db, upcoming[:1], now)
    assert odds_out_of_date(conn, rnd, now=now)


def test_no_update_prompt_for_a_round_over_a_week_away(conn, game_db, round4):
    rnd, upcoming = round4
    now = min(g.start for g in upcoming) - SOON - timedelta(hours=1)
    live_odds(game_db, upcoming[:1], now - timedelta(days=30))
    assert not odds_out_of_date(conn, rnd, now=now)


def test_no_update_prompt_once_every_game_has_started(conn, game_db, round4):
    rnd, upcoming = round4
    now = max(g.start for g in upcoming) + timedelta(minutes=1)
    live_odds(game_db, upcoming[:1], now - timedelta(days=30))
    assert not odds_out_of_date(conn, rnd, now=now)


def test_web_round_says_when_odds_need_updating(game_db, round4):
    from awful.web import api

    rnd, upcoming = round4
    live_odds(game_db, upcoming[:1], upcoming[0].start - timedelta(days=60))
    with closing(db.connect(game_db)) as c:
        detail = api.round_detail(c, 2026, 4)
    assert "odds_stale" in detail


@pytest.mark.parametrize("command", ["round", "streak"])
def test_without_a_round_the_error_names_round(game_db, conn, command):
    played, upcoming = season()
    store(conn, played + upcoming)
    conn.commit()
    result = runner.invoke(app, ["--db", str(game_db), command])
    assert result.exit_code == 2
    assert "Missing argument 'ROUND'." in result.output
    assert "'YEAR'" not in result.output


def test_odds_timing_past_due_and_early(round4):
    rnd, upcoming = round4
    first = min(g.start for g in upcoming)
    assert odds_timing(rnd, now=first - SOON - timedelta(hours=1)) == "early"
    assert odds_timing(rnd, now=first - timedelta(days=2)) == "due"
    assert odds_timing(rnd, now=max(g.start for g in upcoming) + timedelta(minutes=1)) == "past"


def test_odds_but_none_for_the_round_says_so(conn, game_db):
    played, upcoming = season()
    store(conn, played + upcoming)
    conn.commit()
    with (
        closing_conn(odds.historical_db_path(game_db)) as past,
        odds.read_games(game_db) as read,
    ):
        odds.import_history(past, read, spreadsheet([sheet_row(played[0], "Ants", "Bees")]))
    result = streak(conn, known(get_round(conn, 2026, 4)))
    assert result.with_odds and result.odds_missing and result.games == []
    # Round 1 has odds, so it isn't missing them.
    assert not streak(conn, known(get_round(conn, 2026, 1))).odds_missing
    out = runner.invoke(app, ["--db", str(game_db), "streak", "2026", "4"]).output
    assert "No betting odds" in out
    assert "sit this one out" not in out


def test_short_prices_are_judged_to_the_cent_as_shown():
    assert _short(1.2033, 5.2)  # shown as $1.20, as on the web page
    assert not _short(1.206, 5.2)
