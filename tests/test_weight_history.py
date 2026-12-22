# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Weight history (SPEC R40): past rounds use the consensus weights in force then."""

from datetime import UTC, datetime

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from typer.testing import CliRunner

import awful.predicted
from awful import db
from awful.cli import app
from awful.engines import change_weights, consensus_weights, engine_classes, round_start
from awful.web import api

runner = CliRunner()


def at(year, month, day):
    return datetime(year, month, day, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def defaults():
    # Tipping Odds is left out: these databases have no odds.
    return {cls.name: cls.default_weight for cls in engine_classes() if cls.name != "Tipping Odds"}


def test_migration_adds_the_history_table(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert db.weight_snapshots(conn) == []


def test_without_history_every_moment_uses_the_current_weights(conn):
    assert consensus_weights(conn, at=at(2020, 1, 1)) == consensus_weights(conn) == defaults()


def test_first_change_keeps_the_old_weights_for_the_past(conn):
    change_weights(conn, {"Ladder": 100.0} | dict.fromkeys(set(defaults()) - {"Ladder"}, 0.0),
                   now=at(2026, 5, 1))  # fmt: skip
    assert consensus_weights(conn, at=at(2026, 4, 30)) == defaults()
    assert consensus_weights(conn, at=at(2026, 5, 1))["Ladder"] == 100
    assert consensus_weights(conn, at=at(2027, 1, 1))["Ladder"] == 100
    assert consensus_weights(conn)["Ladder"] == 100


def test_each_change_takes_over_from_its_moment(conn):
    names = list(defaults())
    first = dict.fromkeys(names, 100 / len(names))
    second = dict.fromkeys(names, 0.0) | {"Elo": 100.0}
    change_weights(conn, first, now=at(2026, 3, 1))
    change_weights(conn, second, now=at(2026, 6, 1))
    change_weights(conn, None, now=at(2026, 9, 1))  # reset
    assert consensus_weights(conn, at=at(2026, 2, 1)) == defaults()
    assert consensus_weights(conn, at=at(2026, 4, 1)) == first
    assert consensus_weights(conn, at=at(2026, 7, 1)) == second
    assert consensus_weights(conn, at=at(2026, 10, 1)) == defaults()
    assert db.engine_weights(conn) == {}
    assert len(db.weight_snapshots(conn)) == 4


def test_a_second_change_in_the_same_second_replaces_the_first(conn):
    names = list(defaults())
    change_weights(conn, dict.fromkeys(names, 10.0), now=at(2026, 3, 1))
    change_weights(conn, dict.fromkeys(names, 20.0), now=at(2026, 3, 1))
    assert consensus_weights(conn, at=at(2026, 3, 2)) == dict.fromkeys(names, 20.0)


def test_round_start_is_the_first_kickoff():
    games = [game(2026, 3, ANTS, BEES, day=2), game(2026, 3, CATS, DOGS, day=0)]
    assert round_start(games) == games[1].start
    assert round_start([]) is None


@pytest.fixture
def season(tmp_path):
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 90, 60),
            game(2026, 1, CATS, DOGS, 90, 60, day=1),
            game(2026, 2, BEES, ANTS, 90, 60),
            game(2026, 2, DOGS, CATS, 90, 60, day=1),
        ],
    )
    yield conn, path
    conn.close()


def test_rounds_use_the_weights_in_force_when_they_started(season):
    conn, _ = season
    first = db.season_games(conn, 2026)[0].start
    second = db.season_games(conn, 2026)[2].start
    # Between the rounds, hand the whole consensus to Ladder.
    ladder_only = dict.fromkeys(defaults(), 0.0) | {"Ladder": 100.0}
    change_weights(conn, ladder_only, now=first.replace(hour=23))
    assert second > first.replace(hour=23)

    round1 = api.round_detail(conn, 2026, 1)
    round2 = api.round_detail(conn, 2026, 2)
    weight = {r: {e["name"]: e["weight"] for e in d["games"][0]["engines"]}
              for r, d in ((1, round1), (2, round2))}  # fmt: skip
    assert weight[2]["Ladder"] == 100
    assert weight[1]["Ladder"] == defaults()["Ladder"]


def test_consensus_set_records_history(season):
    conn, path = season
    conn.commit()
    conn.close()
    result = runner.invoke(app, ["--db", str(path), "consensus", "set", "Ladder=50"])
    assert result.exit_code == 0, result.output
    conn = db.connect(path)
    snapshots = db.weight_snapshots(conn)
    assert len(snapshots) == 2
    assert snapshots[0][0] == 0 and snapshots[0][1] == defaults()
    assert snapshots[1][1]["Ladder"] == 50
    result = runner.invoke(app, ["--db", str(path), "consensus", "reset"])
    assert result.exit_code == 0, result.output
    assert len(db.weight_snapshots(conn)) >= 2
    conn.close()


def test_after_the_latest_change_rounds_follow_the_live_weights(conn, monkeypatch):
    change_weights(conn, None, now=at(2026, 3, 1))  # reset: records today's defaults
    first = engine_classes()[0]
    monkeypatch.setattr(first, "default_weight", first.default_weight + 5)  # a new release
    assert consensus_weights(conn, at=at(2026, 6, 1)) == consensus_weights(conn)
    assert consensus_weights(conn, at=at(2026, 6, 1))[first.name] == first.default_weight
    # Before the reset, the defaults of the time still hold.
    assert consensus_weights(conn, at=at(2026, 2, 1))[first.name] == first.default_weight - 5


def test_engines_added_later_count_for_nothing_in_past_rounds(conn):
    names = list(defaults())
    db.save_weight_change(
        conn,
        None,
        [(at(2025, 1, 1), {n: 100.0 / (len(names) - 1) for n in names[:-1]}),
         (at(2026, 1, 1), defaults())],
    )  # fmt: skip
    past = consensus_weights(conn, at=at(2025, 6, 1))
    assert past[names[-1]] == 0.0
    assert sum(past.values()) == pytest.approx(100)


def test_a_failed_change_saves_nothing(conn, monkeypatch):
    names = list(defaults())

    def broken(*_args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(db, "_record_weights", broken)
    with pytest.raises(RuntimeError):
        change_weights(conn, dict.fromkeys(names, 10.0), now=at(2026, 3, 1))
    assert db.engine_weights(conn) == {}
    assert db.weight_snapshots(conn) == []


def test_predicted_ladder_tips_each_game_with_its_own_rounds_weights(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "awful.db")
    # Round 1 has a postponed game; round 2 is unplayed.
    store(
        conn,
        [
            game(2026, 1, ANTS, BEES, 90, 60),
            game(2026, 1, CATS, DOGS),
            game(2026, 2, BEES, CATS),
            game(2026, 2, DOGS, ANTS, day=1),
        ],
    )
    games = db.season_games(conn, 2026)
    between = games[0].start.replace(hour=23)
    seen = []
    real = awful.predicted.consensus

    def spy(home_id, predictions, weights=None):
        seen.append((home_id, known(weights)["Ladder"]))
        return real(home_id, predictions, weights)

    monkeypatch.setattr(awful.predicted, "consensus", spy)
    change_weights(conn, dict.fromkeys(defaults(), 0.0) | {"Ladder": 100.0}, now=between)
    api.ladder_detail(conn, 2026, 2)
    by_home = dict(seen)
    assert by_home[CATS] == defaults()["Ladder"]  # round 1's game: round 1's weights
    assert by_home[BEES] == 100  # round 2's game: round 2's weights
    conn.close()
