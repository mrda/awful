# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import dataclasses
import io
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import httpx
import openpyxl
import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from typer.testing import CliRunner

from awful import db, odds
from awful.cli import app
from awful.engines import Matchup
from awful.engines.tipping_odds import PRICE_MARGIN_SCALE, TippingOddsEngine
from awful.squiggle import Team

runner = CliRunner()

HEADER = (
    "Date",
    "Kick Off (local)",
    "Home Team",
    "Away Team",
    "Home Odds",
    "Away Odds",
    "Home Odds Open",
    "Away Odds Open",
    "Home Line Open",
    "Home Odds Close",
    "Away Odds Close",
    "Home Line Close",
)


def spreadsheet(rows) -> bytes:
    """A workbook laid out like AusSportsBetting's: a notes row, then the header."""
    book = openpyxl.Workbook()
    sheet = known(book.active)
    sheet.title = "Data"
    sheet.append([None, None, None, None, "Odds Portal"])
    sheet.append(HEADER)
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def sheet_row(g, home, away, open_=(1.5, 2.6, -10.5), close=(1.4, 3.0, -15.5)):
    local = g.start.astimezone(odds.MELBOURNE)
    return (local.replace(tzinfo=None, hour=0), None, home, away, None, None, *open_, *close)


@pytest.fixture
def game_db(tmp_path):
    return tmp_path / "awful.db"


@pytest.fixture
def conn(game_db):
    conn = db.connect(game_db)
    yield conn
    conn.close()


@pytest.fixture
def odds_conn(game_db):
    """odds-historical.db: AusSportsBetting's past odds."""
    conn = odds.connect(odds.historical_db_path(game_db))
    yield conn
    conn.close()


@pytest.fixture
def live_conn(game_db):
    """odds.db: The Odds API's snapshots."""
    conn = odds.connect(odds.odds_db_path(game_db))
    yield conn
    conn.close()


def matchup(g):
    return Matchup.from_game(g)


# --- teams ------------------------------------------------------------------


def test_team_names_match_squiggle():
    names = [
        "Brisbane Lions",
        "Greater Western Sydney",
        "Melbourne",
        "North Melbourne",
        "Sydney",
        "West Coast",
        "Western Bulldogs",
    ]
    resolve = odds.team_resolver(Team(i, n, n[:3], 1900, 9999) for i, n in enumerate(names))
    assert resolve("Brisbane") == 0
    assert resolve("GWS Giants") == 1
    assert resolve("Greater Western Sydney Giants") == 1
    assert resolve("Melbourne Demons") == 2
    assert resolve("North Melbourne Kangaroos") == 3
    assert resolve("Sydney Swans") == 4
    assert resolve("West Coast Eagles") == 5
    assert resolve("Western Bulldogs") == 6
    assert resolve("Hobart") is None


# --- history ----------------------------------------------------------------


def test_history_import_matches_games_and_flips_swapped_teams(conn, odds_conn, game_db):
    straight = game(2026, 1, ANTS, BEES, 90, 60)
    swapped = game(2026, 2, CATS, DOGS, 50, 80)
    upcoming = game(2026, 3, ANTS, CATS)
    store(conn, [straight, swapped, upcoming])
    db.set_last_sync(conn, datetime(2026, 4, 1, tzinfo=UTC))
    conn.commit()
    content = spreadsheet(
        [
            sheet_row(straight, "Ants", "Bees"),
            sheet_row(swapped, "Dogs", "Cats"),  # listed the other way round
            sheet_row(upcoming, "Ants", "Cats"),  # not played: skipped
            sheet_row(game(2026, 9, ANTS, BEES), "Ants", "Wasps"),  # unknown team
        ]
    )
    with odds.read_games(game_db) as games:
        result = odds.import_history(odds_conn, games, content)
    assert result.games == 2 and result.years == [2026]
    assert result.unmatched == [f"{game(2026, 9, ANTS, BEES).start.date()} Ants v Wasps"]
    assert odds.history_imported(odds_conn)
    rows = {
        (r["game_id"], r["kind"]): r
        for r in odds_conn.execute("SELECT * FROM odds WHERE source = 'aussportsbetting'")
    }
    assert len(rows) == 4
    close = rows[(swapped.id, "close")]
    assert (close["home_price"], close["away_price"], close["home_line"]) == (3.0, 1.4, 15.5)
    assert rows[(straight.id, "open")]["home_line"] == -10.5


def test_game_database_is_only_read(conn, game_db):
    store(conn, [game(2026, 1, ANTS, BEES, 90, 60)])
    conn.commit()
    with odds.read_games(game_db) as games, pytest.raises(sqlite3.OperationalError):
        games.execute("DELETE FROM games")


def test_unreadable_spreadsheet(conn, odds_conn, game_db):
    with odds.read_games(game_db) as games, pytest.raises(odds.OddsError):
        odds.import_history(odds_conn, games, b"not a workbook")


# --- live odds --------------------------------------------------------------


def event(g, home="Ants", away="Bees", books=((1.5, 2.6, -10.5),), start=None):
    return {
        "home_team": home,
        "away_team": away,
        "commence_time": (start or g.start).isoformat().replace("+00:00", "Z"),
        "bookmakers": [
            {
                "key": f"book{i}",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [{"name": home, "price": h}, {"name": away, "price": a}],
                    },
                    {
                        "key": "spreads",
                        "outcomes": [
                            {"name": home, "price": 1.9, "point": line},
                            {"name": away, "price": 1.9, "point": -line},
                        ],
                    },
                ],
            }
            for i, (h, a, line) in enumerate(books)
        ],
    }


def test_live_snapshots_are_added_and_compared(conn, live_conn, game_db):
    upcoming = game(2026, 5, ANTS, BEES)
    store(conn, [upcoming])
    conn.commit()
    early = upcoming.start - timedelta(days=4)
    with odds.read_games(game_db) as games:
        first = odds.store_live(
            live_conn,
            games,
            [event(upcoming, books=((1.5, 2.6, -10.5), (1.6, 2.4, -8.5)))],
            now=early,
        )
        assert (first.games, first.moved, first.tips_changed) == (1, 0, 0)
        assert first.rounds == [(2026, 5)]
        later = odds.store_live(
            live_conn,
            games,
            [event(upcoming, books=((2.4, 1.6, 6.5),))],
            now=early + timedelta(days=2),
        )
    assert (later.games, later.moved, later.tips_changed) == (1, 1, 1)
    assert odds.snapshots(live_conn) == 2
    average = known(odds.latest_live(live_conn, upcoming.id, before=int(early.timestamp()) + 1))
    assert average.home_price == pytest.approx(1.55)
    assert average.home_line == pytest.approx(-9.5)


def test_live_ignores_started_and_unknown_games(conn, live_conn, game_db):
    upcoming = game(2026, 5, ANTS, BEES)
    store(conn, [upcoming])
    conn.commit()
    now = upcoming.start - timedelta(hours=1)
    started = event(upcoming, start=now - timedelta(minutes=5))
    unknown = event(upcoming, home="Cats", away="Dogs")
    with odds.read_games(game_db) as games:
        result = odds.store_live(live_conn, games, [started, unknown], now=now)
    assert result.games == 0
    assert result.unmatched == [f"{upcoming.start.date()} Cats v Dogs"]


def test_fetch_live_sends_the_key_and_no_email():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[], headers={"x-requests-remaining": "498"})

    events, credits = odds.fetch_live("secret", httpx.MockTransport(handler))
    assert (events, credits) == ([], "498")
    assert seen[0].headers["x-api-key"] == "secret"
    assert "@" not in seen[0].headers["user-agent"]
    assert seen[0].url.params["markets"] == "h2h,spreads"


def test_api_key_from_environment_or_file(monkeypatch, tmp_path):
    monkeypatch.delenv(odds.API_KEY_ENV_VAR, raising=False)
    assert odds.api_key() is None
    folder = tmp_path / "cwd"
    folder.mkdir()
    (folder / odds.API_KEY_FILE).write_text("from-file\n")
    assert odds.api_key() == "from-file"
    monkeypatch.setenv(odds.API_KEY_ENV_VAR, "from-env")
    assert odds.api_key() == "from-env"


def test_fetch_live_explains_a_bad_key():
    transport = httpx.MockTransport(lambda request: httpx.Response(401))
    with pytest.raises(odds.OddsError, match="AWFUL_ODDS_API_KEY"):
        odds.fetch_live("wrong", transport)


# --- engine -----------------------------------------------------------------


def _history(conn, odds_conn, game_db, games, rows):
    store(conn, games)
    conn.commit()
    with odds.read_games(game_db) as read:
        odds.import_history(odds_conn, read, spreadsheet(rows))


def test_engine_tips_the_favourite_by_the_line(conn, odds_conn, game_db):
    g = game(2026, 1, ANTS, BEES, 60, 90)
    _history(conn, odds_conn, game_db, [g], [sheet_row(g, "Ants", "Bees", close=(2.5, 1.5, 12.5))])
    p = known(TippingOddsEngine(conn).predict(matchup(g)))
    assert p.winner_id == BEES and p.margin == 12.5
    assert p.note == "$2.50 v $1.50"  # shown beside the engine's name
    assert p.confidence == pytest.approx((1 / 1.5) / (1 / 1.5 + 1 / 2.5))


def test_engine_can_use_opening_odds(conn, odds_conn, game_db):
    g = game(2026, 1, ANTS, BEES, 60, 90)
    row = sheet_row(g, "Ants", "Bees", open_=(1.8, 2.0, -3.5), close=(2.5, 1.5, 12.5))
    _history(conn, odds_conn, game_db, [g], [row])
    engine = TippingOddsEngine(conn)
    engine.historical = "open"
    assert known(engine.predict(matchup(g))).winner_id == ANTS


def test_engine_margin_from_prices_without_a_line(conn, odds_conn, game_db):
    g = game(2026, 1, ANTS, BEES, 60, 90)
    _history(conn, odds_conn, game_db, [g], [sheet_row(g, "Ants", "Bees", close=(1.25, 5.0, None))])
    p = known(TippingOddsEngine(conn).predict(matchup(g)))
    assert p.winner_id == ANTS
    assert p.margin == pytest.approx(PRICE_MARGIN_SCALE * 1.3862944, rel=1e-6)  # log(0.8/0.2)


def test_engine_prefers_the_latest_snapshot_before_the_bounce(conn, live_conn, game_db):
    g = game(2026, 1, ANTS, BEES)
    store(conn, [g])
    conn.commit()
    with odds.read_games(game_db) as read:
        for days, books in ((4, ((1.5, 2.6, -10.5),)), (1, ((2.2, 1.7, 4.5),))):
            odds.store_live(
                live_conn, read, [event(g, books=books)], now=g.start - timedelta(days=days)
            )
        # A snapshot after the bounce (stored directly) must never be used.
        live_conn.execute(
            "UPDATE odds SET fetched_unix = ? WHERE fetched_unix = ?",
            (
                int((g.start + timedelta(hours=1)).timestamp()),
                int((g.start - timedelta(days=1)).timestamp()),
            ),
        )
        live_conn.commit()
    assert known(TippingOddsEngine(conn).predict(matchup(g))).winner_id == ANTS


def test_engine_reads_both_databases(conn, odds_conn, live_conn, game_db):
    past = game(2026, 1, ANTS, BEES, 60, 90)
    upcoming = game(2026, 2, ANTS, BEES)
    _history(conn, odds_conn, game_db, [past, upcoming], [sheet_row(past, "Ants", "Bees")])
    with odds.read_games(game_db) as read:
        odds.store_live(
            live_conn,
            read,
            [event(upcoming, books=((2.4, 1.6, 6.5),))],
            now=upcoming.start - timedelta(days=1),
        )
    engine = TippingOddsEngine(conn)
    assert known(engine.predict(matchup(past))).winner_id == ANTS  # odds-historical.db
    assert known(engine.predict(matchup(upcoming))).winner_id == BEES  # odds.db


def test_short_prices_are_picked_out():
    from awful.engines.tipping_odds import note_parts

    assert note_parts("$1.20 v $5.20") == [("$1.20", True), (" v $5.20", False)]
    assert note_parts("$6.80 v $1.12") == [("$6.80 v ", False), ("$1.12", True)]
    assert note_parts("$1.21 v $5.10") == [("$1.21 v $5.10", False)]
    assert note_parts("line −9.5") == [("line −9.5", False)]


def test_odds_note_without_prices_shows_the_line():
    from awful.engines.tipping_odds import odds_note

    assert odds_note(odds.GameOdds(None, None, -9.5, "x")) == "line −9.5"
    assert odds_note(odds.GameOdds(None, None, None, "x")) is None


def test_round_view_and_api_show_the_odds(conn, odds_conn, game_db):
    from awful.engines import consensus_weights, load_engines, predict_games
    from awful.roundinfo import round_info
    from awful.rounds import get_round

    g = game(2026, 1, ANTS, BEES, 60, 90)
    _history(conn, odds_conn, game_db, [g], [sheet_row(g, "Ants", "Bees", close=(2.5, 1.5, 12.5))])
    rnd = known(get_round(conn, 2026, 1))
    engines = load_engines(conn)
    teams = {t.id: t for t in db.teams(conn)}
    info = round_info(
        rnd,
        teams,
        predict_games(engines, rnd.games),
        [e.name for e in engines],
        consensus_weights(conn),
    )
    lines = {line.name: line for line in info.games[0].engines}
    assert lines["Tipping Odds"].note == "$2.50 v $1.50"
    assert lines["Elo"].note is None


def test_no_odds_databases_hide_the_engine(conn, game_db):
    """Without odds-historical.db or odds.db, Tipping Odds isn't shown anywhere: not in
    the engines, the weights, or a game's engine list, and no odds database is created."""
    from awful.engines import consensus_weights, engine_classes, find_engine, load_engines
    from awful.web import api

    store(conn, [game(2026, 1, ANTS, BEES, 90, 60), game(2026, 2, ANTS, BEES)])
    conn.commit()
    assert not TippingOddsEngine.available(conn)
    assert "Tipping Odds" not in [c.name for c in engine_classes(conn)]
    assert "Tipping Odds" not in [e.name for e in load_engines(conn)]
    assert "Tipping Odds" not in consensus_weights(conn)
    assert find_engine("tipping odds", conn) is None
    detail = api.round_detail(conn, 2026, 1)
    assert "Tipping Odds" not in [e["name"] for e in detail["games"][0]["engines"]]
    assert "Tipping Odds" not in api.seasons(conn)["weights"]
    assert not odds.odds_db_path(game_db).exists()
    assert not odds.historical_db_path(game_db).exists()


def test_odds_in_either_database_show_the_engine(conn, odds_conn, live_conn, game_db):
    from awful.engines import consensus_weights, load_engines

    g = game(2026, 1, ANTS, BEES, 90, 60)
    store(conn, [g])
    conn.commit()
    assert not TippingOddsEngine.available(conn)  # empty databases: still nothing to show
    _history(conn, odds_conn, game_db, [g], [sheet_row(g, "Ants", "Bees")])
    assert TippingOddsEngine.available(conn)
    assert "Tipping Odds" in [e.name for e in load_engines(conn)]
    assert consensus_weights(conn)["Tipping Odds"] == 0
    odds_conn.execute("DELETE FROM odds")
    odds_conn.commit()
    upcoming = game(2026, 2, ANTS, BEES)
    store(conn, [g, upcoming])
    conn.commit()
    with odds.read_games(game_db) as read:
        odds.store_live(live_conn, read, [event(upcoming)], now=upcoming.start - timedelta(days=1))
    assert TippingOddsEngine.available(conn)  # odds.db alone is enough


def test_api_gives_each_game_its_odds_for_the_streak_list(conn, odds_conn, game_db):
    from awful.web import api

    g = game(2026, 1, ANTS, BEES, 90, 60)
    store(conn, [g])
    conn.commit()
    seasons = api.seasons(conn)
    assert seasons["odds"] is False  # no Streak button without odds
    assert seasons["short_price"] == 1.20
    assert api.round_detail(conn, 2026, 1)["games"][0]["odds"] is None
    _history(
        conn, odds_conn, game_db, [g], [sheet_row(g, "Ants", "Bees", close=(1.123, 6.5, -40.5))]
    )
    assert api.seasons(conn)["odds"] is True
    assert api.round_detail(conn, 2026, 1)["games"][0]["odds"] == {"home": 1.12, "away": 6.5}


def test_engine_abstains_without_odds(conn):
    g = game(2026, 1, ANTS, BEES)
    store(conn, [g])
    assert TippingOddsEngine(conn).predict(matchup(g)) is None


def test_engine_abstains_for_an_in_memory_database():
    conn = sqlite3.connect(":memory:")
    with closing(conn):
        engine = TippingOddsEngine(conn)
        m = Matchup(2026, 1, ANTS, BEES, "M.C.G.", datetime(2026, 3, 1, tzinfo=UTC))
        assert engine.predict(m) is None


# --- awful update-odds ------------------------------------------------------


@pytest.fixture
def stored(conn):
    played = game(2026, 1, ANTS, BEES, 90, 60)
    store(conn, [played])
    db.set_last_sync(conn, datetime(2026, 4, 1, tzinfo=UTC))
    conn.commit()
    return played


def test_update_odds_needs_game_data(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "none.db"), "update-odds"])
    assert result.exit_code == 1
    assert "awful update" in result.output


def test_update_odds_imports_history_once(monkeypatch, game_db, stored):
    assert not odds.historical_db_path(game_db).exists()
    downloads = []

    def download():
        downloads.append(1)
        return spreadsheet([sheet_row(stored, "Ants", "Bees")])

    monkeypatch.setattr(odds, "download_history", download)
    monkeypatch.delenv(odds.API_KEY_ENV_VAR, raising=False)
    first = runner.invoke(app, ["--db", str(game_db), "update-odds"])
    assert first.exit_code == 0, first.output
    assert "Past odds · 2026 · 1 games" in first.output
    assert "you need a key for The Odds API" in first.output
    assert "https://the-odds-api.com/" in first.output
    assert ".the-odds-api-key.txt" in first.output and "AWFUL_ODDS_API_KEY" in first.output
    second = runner.invoke(app, ["--db", str(game_db), "update-odds"])
    assert second.exit_code == 0
    assert len(downloads) == 1
    assert "Past odds" not in second.output
    assert odds.historical_db_path(game_db).exists()
    assert not odds.odds_db_path(game_db).exists()  # no key: no current odds


def test_update_odds_fetches_current_odds(monkeypatch, conn, game_db, stored):
    upcoming = game(2099, 1, ANTS, BEES)
    store(conn, [stored, upcoming])
    conn.commit()
    monkeypatch.setattr(odds, "download_history", lambda: spreadsheet([]))
    monkeypatch.setenv(odds.API_KEY_ENV_VAR, "secret")
    monkeypatch.setattr(odds, "fetch_live", lambda key: ([event(upcoming)], "497"))
    result = runner.invoke(app, ["--db", str(game_db), "update-odds"])
    assert result.exit_code == 0, result.output
    assert "Current odds · 2099 Round 1 · 1 game · 497 credits left" in result.output
    with closing(odds.connect(odds.odds_db_path(game_db))) as live:
        assert odds.snapshots(live) == 1
    with closing(odds.connect(odds.historical_db_path(game_db))) as past:
        assert past.execute("SELECT COUNT(*) FROM odds WHERE kind = 'live'").fetchone()[0] == 0


def test_update_odds_reports_a_failure(monkeypatch, game_db, stored):
    def fail():
        raise odds.OddsError("Could not reach AusSportsBetting")

    monkeypatch.setattr(odds, "download_history", fail)
    result = runner.invoke(app, ["--db", str(game_db), "update-odds"])
    assert result.exit_code == 1
    assert "Could not reach AusSportsBetting" in result.output


def test_update_odds_needs_stored_games(monkeypatch, conn, game_db):
    monkeypatch.setattr(odds, "download_history", lambda: pytest.fail("nothing to match"))
    result = runner.invoke(app, ["--db", str(game_db), "update-odds"])  # an empty database
    assert result.exit_code == 1
    assert "No AFL data yet" in result.output and "awful update" in result.output


def test_history_isnt_marked_imported_until_the_games_are_all_there(conn, odds_conn, game_db):
    played = game(2026, 1, ANTS, BEES, 90, 60)
    content = spreadsheet([sheet_row(played, "Ants", "Bees")])
    with odds.read_games(game_db) as games:
        odds.import_history(odds_conn, games, content)
        assert not odds.history_imported(odds_conn)  # no games
        store(conn, [played])
        conn.commit()
        assert odds.import_history(odds_conn, games, content).games == 1
        assert not odds.history_imported(odds_conn)  # the first download never finished
        db.set_last_sync(conn, datetime(2026, 4, 1, tzinfo=UTC))
        conn.commit()
        odds.import_history(odds_conn, games, content)
        assert odds.history_imported(odds_conn)


def test_an_import_of_nothing_is_done_again(odds_conn):
    odds.set_meta(odds_conn, "history_imported", "2026-04-01")  # as older versions left it
    assert not odds.history_imported(odds_conn)


def test_update_odds_says_when_no_game_is_in_the_fixture(monkeypatch, game_db, stored):
    missing = game(2099, 1, ANTS, BEES)  # bookmakers have it, the stored fixture doesn't
    monkeypatch.setattr(odds, "download_history", lambda: spreadsheet([]))
    monkeypatch.setenv(odds.API_KEY_ENV_VAR, "secret")
    monkeypatch.setattr(odds, "fetch_live", lambda key: ([event(missing)], "497"))
    result = runner.invoke(app, ["--db", str(game_db), "update-odds"], env={"COLUMNS": "200"})
    assert result.exit_code == 0, result.output
    assert "1 game with odds isn't in the fixture yet" in result.output
    assert "Run awful update" in result.output and "497 credits left" in result.output
    assert "No upcoming games have odds" not in result.output


def test_update_odds_on_an_older_database_says_to_update(monkeypatch, conn, game_db, stored):
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION - 1}")
    monkeypatch.setattr(odds, "download_history", lambda: pytest.fail("shouldn't get this far"))
    result = runner.invoke(app, ["--db", str(game_db), "update-odds"])
    assert result.exit_code == 1
    assert "older awful" in result.output and "awful update" in result.output


def test_consensus_set_says_when_it_drops_tipping_odds(conn, game_db, stored):
    db.set_engine_weights(conn, {"Tipping Odds": 7, "Ladder": 93})  # and no odds files now
    args = ["--db", str(game_db), "consensus", "set", "Elo=20"]
    first = runner.invoke(app, args, env={"COLUMNS": "200"})
    assert first.exit_code == 0, first.output
    assert "Tipping Odds' saved 7% was dropped" in first.output
    assert "was dropped" not in runner.invoke(app, args, env={"COLUMNS": "200"}).output


def test_odds_are_found_when_the_database_is_a_link(tmp_path, conn, game_db, stored):
    link = tmp_path / "elsewhere" / "awful.db"
    link.parent.mkdir()
    link.symlink_to(game_db)
    assert odds.odds_db_path(link) == odds.odds_db_path(game_db)
    assert odds.historical_db_path(link) == odds.historical_db_path(game_db)


def test_a_game_keeps_its_odds_when_it_moves_round(conn, game_db, stored):
    upcoming = game(2099, 1, ANTS, BEES)
    store(conn, [stored, upcoming])
    with closing(odds.connect(odds.odds_db_path(game_db))) as live:
        odds.store_live(live, conn, [event(upcoming)])
    moved = dataclasses.replace(upcoming, round=2)
    engine = TippingOddsEngine(conn)
    assert engine.odds_for(Matchup.from_game(moved)) is not None
    assert engine.odds_for(Matchup.from_game(dataclasses.replace(moved, id=10**7))) is None


@pytest.mark.parametrize("key", ["“abc123”", "\ufeffabc123", "abc\n123"])
def test_a_badly_pasted_key_is_named_as_the_problem(key):
    with pytest.raises(odds.OddsError, match="Your key for The Odds API"):
        odds.fetch_live(key)
