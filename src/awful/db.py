# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""SQLite storage for teams and games."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from awful.squiggle import Game, Team
from awful.venues import ALIASES, canonical

SCHEMA_VERSION = 6

_SCHEMA_V1 = """
CREATE TABLE teams (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    abbrev      TEXT NOT NULL,
    debut       INTEGER NOT NULL,
    retirement  INTEGER NOT NULL
);

CREATE TABLE games (
    id          INTEGER PRIMARY KEY,
    year        INTEGER NOT NULL,
    round       INTEGER NOT NULL,
    roundname   TEXT NOT NULL,
    is_final    INTEGER NOT NULL,
    start_unix  INTEGER NOT NULL,
    venue       TEXT NOT NULL,
    hteam_id    INTEGER,
    ateam_id    INTEGER,
    hscore      INTEGER NOT NULL,
    ascore      INTEGER NOT NULL,
    complete    INTEGER NOT NULL,
    winner_id   INTEGER,
    updated     TEXT NOT NULL
);

CREATE INDEX games_year_round ON games (year, round);
CREATE INDEX games_hteam ON games (hteam_id);
CREATE INDEX games_ateam ON games (ateam_id);

CREATE TABLE meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""


def _canonicalise_venues(conn: sqlite3.Connection) -> None:
    """Rewrite stored venue names to their canonical form (see awful.venues).

    Re-run this as a new migration whenever ALIASES gains entries.
    """
    conn.executemany(
        "UPDATE games SET venue = ? WHERE venue = ?", [(new, old) for old, new in ALIASES.items()]
    )


_SCHEMA_V3 = """
CREATE TABLE engine_weights (
    engine  TEXT PRIMARY KEY,
    weight  REAL NOT NULL CHECK (weight >= 0)
);
"""

# Every consensus weight change, so a past round can use the weights in force then
# (SPEC R40). A snapshot is every engine's weight at one moment.
_SCHEMA_V4 = """
CREATE TABLE weight_history (
    effective_unix  INTEGER NOT NULL,
    engine          TEXT NOT NULL,
    weight          REAL NOT NULL CHECK (weight >= 0),
    PRIMARY KEY (effective_unix, engine)
);
"""

# Goals and behinds, for scoring shots and "G.B (P)" scores. Seasons stored before this
# have none: the next sync re-fetches them once (see has_shots).
_SCHEMA_V5 = """
ALTER TABLE games ADD COLUMN hgoals INTEGER;
ALTER TABLE games ADD COLUMN hbehinds INTEGER;
ALTER TABLE games ADD COLUMN agoals INTEGER;
ALTER TABLE games ADD COLUMN abehinds INTEGER;
"""

# The best tipping percentage anyone managed each season, to compare awful with (SPEC R55).
# Gathered by hand from web searches, so approximate. Correct or add a season with a new
# migration: databases that have had this one won't run it again.
_SCHEMA_V6 = """
CREATE TABLE best_tipping (
    year        INTEGER PRIMARY KEY,
    percentage  REAL NOT NULL CHECK (percentage BETWEEN 0 AND 100)
);
"""
_BEST_TIPPING = {
    2017: 76.0,
    2018: 76.8,
    2019: 78.0,
    2020: 79.0,
    2021: 79.0,
    2022: 78.0,
    2023: 79.0,
    2024: 77.0,
    2025: 79.7,
    2026: 74.8,
}


def _add_best_tipping(conn: sqlite3.Connection) -> None:
    run_script(conn, _SCHEMA_V6)
    conn.executemany(
        "INSERT INTO best_tipping (year, percentage) VALUES (?, ?)", _BEST_TIPPING.items()
    )


def run_script(conn: sqlite3.Connection, script: str) -> None:
    """Run each statement of `script` in the caller's transaction (executescript would
    commit it first, so a failure part way couldn't be undone). No ";" inside a statement."""
    for statement in script.split(";"):
        if statement.strip():
            conn.execute(statement)


_MIGRATIONS = {
    1: lambda conn: run_script(conn, _SCHEMA_V1),
    2: _canonicalise_venues,
    3: lambda conn: conn.execute(_SCHEMA_V3),
    4: lambda conn: run_script(conn, _SCHEMA_V4),
    5: lambda conn: run_script(conn, _SCHEMA_V5),
    6: _add_best_tipping,
}


def connect(path: Path) -> sqlite3.Connection:
    """Open (creating if needed) the database at `path` and bring its schema up to date."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Apply the migrations the database hasn't had, all or nothing."""
    if _version(conn) >= SCHEMA_VERSION:
        return
    with conn:
        conn.execute("BEGIN IMMEDIATE")  # sqlite3 doesn't start one for CREATE or ALTER
        # Read again now it's locked: another awful may have just done this.
        for version in range(_version(conn) + 1, SCHEMA_VERSION + 1):
            _MIGRATIONS[version](conn)
            conn.execute(f"PRAGMA user_version = {version}")


def _version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


# --- meta -------------------------------------------------------------------


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def last_sync(conn: sqlite3.Connection) -> datetime | None:
    value = get_meta(conn, "last_sync")
    return datetime.fromisoformat(value) if value else None


def set_last_sync(conn: sqlite3.Connection, when: datetime) -> None:
    set_meta(conn, "last_sync", when.astimezone(UTC).isoformat())


# --- consensus weights ------------------------------------------------------


def engine_weights(conn: sqlite3.Connection) -> dict[str, float]:
    """Consensus weights the user has set, as percentages keyed by engine name."""
    return {r["engine"]: r["weight"] for r in conn.execute("SELECT * FROM engine_weights")}


def set_engine_weights(conn: sqlite3.Connection, weights: dict[str, float]) -> None:
    """Replace all stored consensus weights."""
    with conn:
        conn.execute("DELETE FROM engine_weights")
        conn.executemany(
            "INSERT INTO engine_weights (engine, weight) VALUES (?, ?)", weights.items()
        )


def clear_engine_weights(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("DELETE FROM engine_weights")


def weight_snapshots(conn: sqlite3.Connection) -> list[tuple[int, dict[str, float]]]:
    """Recorded consensus weights, oldest first: (in force from, unix time; weights)."""
    snapshots: dict[int, dict[str, float]] = {}
    for row in conn.execute("SELECT * FROM weight_history ORDER BY effective_unix, engine"):
        snapshots.setdefault(row["effective_unix"], {})[row["engine"]] = row["weight"]
    return list(snapshots.items())


def _record_weights(conn: sqlite3.Connection, weights: dict[str, float], when: datetime) -> None:
    """Record `weights` as in force from `when` (replacing a snapshot at the same second).
    The caller commits."""
    unix = int(when.timestamp())
    conn.execute("DELETE FROM weight_history WHERE effective_unix = ?", (unix,))
    conn.executemany(
        "INSERT INTO weight_history (effective_unix, engine, weight) VALUES (?, ?, ?)",
        [(unix, name, weight) for name, weight in weights.items()],
    )


def save_weight_change(
    conn: sqlite3.Connection,
    stored: dict[str, float] | None,
    snapshots: list[tuple[datetime, dict[str, float]]],
) -> None:
    """In one transaction: make the user's stored weights `stored` (None clears them,
    restoring the defaults) and record each (in force from, weights) snapshot."""
    with conn:
        conn.execute("DELETE FROM engine_weights")
        if stored is not None:
            conn.executemany(
                "INSERT INTO engine_weights (engine, weight) VALUES (?, ?)", stored.items()
            )
        for when, weights in snapshots:
            _record_weights(conn, weights, when)


# --- writes -----------------------------------------------------------------


def upsert_teams(conn: sqlite3.Connection, teams: Iterable[Team]) -> None:
    conn.executemany(
        "INSERT INTO teams (id, name, abbrev, debut, retirement)"
        " VALUES (:id, :name, :abbrev, :debut, :retirement)"
        " ON CONFLICT (id) DO UPDATE SET name = excluded.name, abbrev = excluded.abbrev,"
        " debut = excluded.debut, retirement = excluded.retirement",
        [
            {
                "id": t.id,
                "name": t.name,
                "abbrev": t.abbrev,
                "debut": t.debut,
                "retirement": t.retirement,
            }
            for t in teams
        ],
    )


_GAME_COLUMNS = (
    "id",
    "year",
    "round",
    "roundname",
    "is_final",
    "start_unix",
    "venue",
    "hteam_id",
    "ateam_id",
    "hscore",
    "ascore",
    "complete",
    "winner_id",
    "updated",
    "hgoals",
    "hbehinds",
    "agoals",
    "abehinds",
)


def _game_params(g: Game) -> dict:
    return {
        "id": g.id,
        "year": g.year,
        "round": g.round,
        "roundname": g.roundname,
        "is_final": g.is_final,
        "start_unix": int(g.start.timestamp()),
        "venue": canonical(g.venue),
        "hteam_id": g.hteam_id,
        "ateam_id": g.ateam_id,
        "hscore": g.hscore,
        "ascore": g.ascore,
        "complete": g.complete,
        "winner_id": g.winner_id,
        "updated": g.updated,
        "hgoals": g.hgoals,
        "hbehinds": g.hbehinds,
        "agoals": g.agoals,
        "abehinds": g.abehinds,
    }


def replace_season(conn: sqlite3.Connection, year: int, games: list[Game]) -> None:
    """Make the stored games for `year` exactly match `games` (upsert, drop the rest)."""
    if any(g.year != year for g in games):
        raise ValueError(f"replace_season({year}) given games from another season")
    columns = ", ".join(_GAME_COLUMNS)
    placeholders = ", ".join(f":{c}" for c in _GAME_COLUMNS)
    updates = ", ".join(f"{c} = excluded.{c}" for c in _GAME_COLUMNS if c != "id")
    conn.executemany(
        f"INSERT INTO games ({columns}) VALUES ({placeholders})"
        f" ON CONFLICT (id) DO UPDATE SET {updates}",
        [_game_params(g) for g in games],
    )
    keep = [g.id for g in games]
    conn.execute(
        "DELETE FROM games WHERE year = ? AND id NOT IN (SELECT value FROM json_each(?))",
        (year, str(keep)),
    )


# --- reads ------------------------------------------------------------------


def _row_to_game(row: sqlite3.Row) -> Game:
    return Game(
        id=row["id"],
        year=row["year"],
        round=row["round"],
        roundname=row["roundname"],
        is_final=row["is_final"],
        start=datetime.fromtimestamp(row["start_unix"], tz=UTC),
        venue=row["venue"],
        hteam_id=row["hteam_id"],
        ateam_id=row["ateam_id"],
        hscore=row["hscore"],
        ascore=row["ascore"],
        complete=row["complete"],
        winner_id=row["winner_id"],
        updated=row["updated"],
        hgoals=row["hgoals"],
        hbehinds=row["hbehinds"],
        agoals=row["agoals"],
        abehinds=row["abehinds"],
    )


def games_where(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[Game]:
    """Run a `SELECT * FROM games ...` query and return the rows as Games."""
    return [_row_to_game(r) for r in conn.execute(sql, params).fetchall()]


def season_games(conn: sqlite3.Connection, year: int) -> list[Game]:
    return games_where(conn, "SELECT * FROM games WHERE year = ? ORDER BY start_unix, id", (year,))


def teams(conn: sqlite3.Connection) -> list[Team]:
    rows = conn.execute("SELECT * FROM teams ORDER BY name").fetchall()
    return [Team(r["id"], r["name"], r["abbrev"], r["debut"], r["retirement"]) for r in rows]


def best_tipping(conn: sqlite3.Connection) -> dict[int, float]:
    """The best tipping percentage anyone managed, by season, oldest first (SPEC R55)."""
    rows = conn.execute("SELECT year, percentage FROM best_tipping ORDER BY year")
    return {r["year"]: r["percentage"] for r in rows}


def is_season_complete(conn: sqlite3.Connection, year: int) -> bool:
    """True if `year` is stored and every one of its games has been played."""
    total, unplayed = conn.execute(
        "SELECT COUNT(*), COUNT(*) FILTER (WHERE complete < 100) FROM games WHERE year = ?",
        (year,),
    ).fetchone()
    return total > 0 and unplayed == 0


def has_shots(conn: sqlite3.Connection, year: int) -> bool:
    """True if every played game of `year` has its goals and behinds stored."""
    missing = conn.execute(
        "SELECT COUNT(*) FROM games WHERE year = ? AND complete = 100"
        " AND (hgoals IS NULL OR hbehinds IS NULL OR agoals IS NULL OR abehinds IS NULL)",
        (year,),
    ).fetchone()[0]
    return missing == 0


def stored_years(conn: sqlite3.Connection) -> list[int]:
    return [r[0] for r in conn.execute("SELECT DISTINCT year FROM games ORDER BY year")]


def has_season(conn: sqlite3.Connection, year: int) -> bool:
    return conn.execute("SELECT EXISTS (SELECT 1 FROM games WHERE year = ?)", (year,)).fetchone()[0]


def is_empty(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT NOT EXISTS (SELECT 1 FROM games)").fetchone()[0] == 1
