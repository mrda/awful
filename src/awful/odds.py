# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Betting odds, kept in two databases of their own beside the game data (SPEC R52).

One database per source:

- odds-historical.db: AusSportsBetting's AFL spreadsheet (opening and closing
  head-to-head prices and line, 2013 onwards). Imported once. Its terms allow personal use
  only, so this database must never be committed or published.
- odds.db: The Odds API (free plan, needs a key in AWFUL_ODDS_API_KEY). Each run adds a
  snapshot per bookmaker for games not yet started, so odds taken early in a round and
  later in it are both kept.

The game database is only ever read.
"""

from __future__ import annotations

import io
import os
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from awful import __version__, config
from awful.config import MELBOURNE
from awful.squiggle import Game, Team

ODDS_DB_NAME = "odds.db"  # The Odds API snapshots
HISTORICAL_DB_NAME = "odds-historical.db"  # AusSportsBetting
SCHEMA_VERSION = 1

HISTORY_URL = "https://www.aussportsbetting.com/historical_data/afl.xlsx"
ODDS_API_URL = "https://api.the-odds-api.com/v4/sports/aussierules_afl/odds"
API_KEY_ENV_VAR = "AWFUL_ODDS_API_KEY"
# Or a file in the current folder holding just the key (git-ignored).
API_KEY_FILE = ".the-odds-api-key.txt"
API_KEY_URL = "https://the-odds-api.com/"
# Head-to-head and line, Australian bookmakers: 2 of the free plan's 500 monthly credits.
API_PARAMS = {"regions": "au", "markets": "h2h,spreads", "oddsFormat": "decimal"}
TIMEOUT = 30.0
# Neither source needs to know who you are: send no email address.
USER_AGENT = f"awful/{__version__}"

HISTORY_SOURCE = "aussportsbetting"
LIVE_SOURCE = "the-odds-api"

_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE odds (
    game_id     INTEGER NOT NULL,          -- Squiggle game id
    year        INTEGER NOT NULL,
    round       INTEGER NOT NULL,
    home_id     INTEGER NOT NULL,
    away_id     INTEGER NOT NULL,
    start_unix  INTEGER NOT NULL,          -- the bounce
    source      TEXT NOT NULL,
    kind        TEXT NOT NULL,             -- 'open' or 'close' (history), 'live' (snapshot)
    fetched_unix INTEGER,                  -- when a live snapshot was taken
    bookmaker   TEXT NOT NULL,
    home_price  REAL,                      -- decimal head-to-head prices
    away_price  REAL,
    home_line   REAL,                      -- home team's line: -12.5 = gives 12.5 start
    UNIQUE (game_id, source, kind, fetched_unix, bookmaker)
);
CREATE INDEX odds_matchup ON odds (year, round, home_id, away_id);
"""


class OddsError(Exception):
    """A source couldn't be reached or returned something unexpected."""


def odds_db_path(game_db: Path) -> Path:
    """Where The Odds API's snapshots go for a game database: odds.db beside it."""
    return game_db.resolve().with_name(ODDS_DB_NAME)  # beside the real file, if it's a link


def historical_db_path(game_db: Path) -> Path:
    """Where AusSportsBetting's history goes for a game database: odds-historical.db."""
    return game_db.resolve().with_name(HISTORICAL_DB_NAME)


def connect(path: Path) -> sqlite3.Connection:
    """Open (creating if needed) an odds database."""
    from awful import db

    def outdated() -> bool:
        return conn.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION

    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    if outdated():
        with conn:  # all or nothing
            conn.execute("BEGIN IMMEDIATE")
            if outdated():  # still, now it's locked
                db.run_script(conn, _SCHEMA)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return conn


@contextmanager
def read_games(game_db: Path) -> Iterator[sqlite3.Connection]:
    """The game database, opened read-only: updating odds never changes it, so one an
    older awful made has to be brought up to date first."""
    from awful import db

    conn = sqlite3.connect(f"{game_db.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    with closing(conn):
        if conn.execute("PRAGMA user_version").fetchone()[0] < db.SCHEMA_VERSION:
            raise OddsError("The game database is from an older awful; run awful update first")
        yield conn


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


# --- matching teams and games -----------------------------------------------

# Names the sources use that don't start with Squiggle's name or vice versa.
_ALIASES = {"gws giants": "Greater Western Sydney", "gws": "Greater Western Sydney"}


def team_resolver(teams: Iterable[Team]):
    """A function from a source's team name to a Squiggle team id (None if unknown).

    Matches exactly, through _ALIASES, or by the longest name one starts with
    ("Brisbane" -> Brisbane Lions, "Sydney Swans" -> Sydney, but never
    "North Melbourne Kangaroos" -> Melbourne).
    """
    by_name = {t.name.casefold(): t.id for t in teams}

    def resolve(name: str) -> int | None:
        key = name.strip().casefold()
        key = _ALIASES.get(key, key).casefold()
        if key in by_name:
            return by_name[key]
        matches = [
            (len(n), team_id)
            for n, team_id in by_name.items()
            if key.startswith(n + " ") or n.startswith(key + " ")
        ]
        return max(matches)[1] if matches else None

    return resolve


@dataclass(frozen=True, slots=True)
class GameOdds:
    """One bookmaker's prices for one game, from the home team's side."""

    home_price: float | None
    away_price: float | None
    home_line: float | None
    bookmaker: str


def _find_game(
    games: list[Game], home_id: int, away_id: int, day: date
) -> tuple[Game, bool] | None:
    """The stored game between these teams within a day of `day` (local time).

    Returns (game, swapped): swapped if the source lists the teams the other way round,
    as happens at neutral grounds. None if no game matches, or more than one does.
    """
    found = []
    for g in games:
        teams = (g.hteam_id, g.ateam_id)
        if teams not in ((home_id, away_id), (away_id, home_id)):
            continue
        if abs((g.start.astimezone(MELBOURNE).date() - day).days) <= 1:
            found.append((g, teams == (away_id, home_id)))
    return found[0] if len(found) == 1 else None


def _flip(odds: GameOdds) -> GameOdds:
    line = None if odds.home_line is None else -odds.home_line
    return GameOdds(odds.away_price, odds.home_price, line, odds.bookmaker)


def _row(g: Game, source: str, kind: str, fetched: int | None, o: GameOdds) -> dict[str, Any]:
    return {
        "game_id": g.id,
        "year": g.year,
        "round": g.round,
        "home_id": g.hteam_id,
        "away_id": g.ateam_id,
        "start_unix": int(g.start.timestamp()),
        "source": source,
        "kind": kind,
        "fetched_unix": fetched,
        "bookmaker": o.bookmaker,
        "home_price": o.home_price,
        "away_price": o.away_price,
        "home_line": o.home_line,
    }


def _insert(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO odds (game_id, year, round, home_id, away_id, start_unix,"
        " source, kind, fetched_unix, bookmaker, home_price, away_price, home_line)"
        " VALUES (:game_id, :year, :round, :home_id, :away_id, :start_unix, :source, :kind,"
        " :fetched_unix, :bookmaker, :home_price, :away_price, :home_line)",
        rows,
    )


# --- history: AusSportsBetting ----------------------------------------------


@dataclass
class HistoryResult:
    years: list[int] = field(default_factory=list)
    games: int = 0
    unmatched: list[str] = field(default_factory=list)  # "2024-05-02 Ants v Bees"


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def parse_history(content: bytes) -> list[dict[str, Any]]:
    """The spreadsheet's games: date, teams, and opening and closing prices and line."""
    import openpyxl  # only needed for the one-off import

    try:
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        rows = list(book["Data"].iter_rows(values_only=True))
    except Exception as exc:  # a bad download: not a workbook, or no Data sheet
        raise OddsError(f"The odds spreadsheet couldn't be read: {exc}") from exc
    header = next((i for i, r in enumerate(rows) if r and r[0] == "Date"), None)
    if header is None:
        raise OddsError("The odds spreadsheet has no Date column")
    col = {name: i for i, name in enumerate(rows[header]) if name}
    games = []
    for r in rows[header + 1 :]:
        when = r[col["Date"]] if r else None
        if not isinstance(when, datetime):
            continue
        cell = {name: r[i] if i < len(r) else None for name, i in col.items()}
        games.append(
            {
                "date": when.date(),
                "home": str(cell["Home Team"]),
                "away": str(cell["Away Team"]),
                **{
                    kind: GameOdds(
                        _number(cell.get(f"Home Odds {label}")),
                        _number(cell.get(f"Away Odds {label}")),
                        _number(cell.get(f"Home Line {label}")),
                        HISTORY_SOURCE,
                    )
                    for kind, label in (("open", "Open"), ("close", "Close"))
                },
                # Before 2013 there's only one price per team, surveyed near the bounce.
                "price": GameOdds(
                    _number(cell.get("Home Odds")),
                    _number(cell.get("Away Odds")),
                    None,
                    HISTORY_SOURCE,
                ),
            }
        )
    return games


def import_history(
    odds_conn: sqlite3.Connection,
    games_conn: sqlite3.Connection,
    content: bytes,
) -> HistoryResult:
    """Store the spreadsheet's odds for every completed game in the game database.

    It only counts as imported, and so isn't fetched again, once the game database has had
    a complete download: before that, seasons still to come would never get their odds."""
    from awful import db  # the game database's row helpers; read-only use

    resolve = team_resolver(db.teams(games_conn))
    stored = db.games_where(games_conn, "SELECT * FROM games WHERE hteam_id IS NOT NULL")
    by_year: dict[int, list[Game]] = {}
    for g in stored:
        by_year.setdefault(g.year, []).append(g)
    result = HistoryResult()
    rows: list[dict[str, Any]] = []
    matched: set[int] = set()
    for entry in parse_history(content):
        year = entry["date"].year
        if year not in by_year:
            continue
        home, away = resolve(entry["home"]), resolve(entry["away"])
        found = (
            None
            if home is None or away is None
            else _find_game(by_year[year], home, away, entry["date"])
        )
        if found is None:
            result.unmatched.append(f"{entry['date']} {entry['home']} v {entry['away']}")
            continue
        g, swapped = found
        if not g.is_complete:
            continue  # history is for played games; upcoming ones come from The Odds API
        matched.add(g.id)
        for kind in ("open", "close"):
            o = entry[kind]
            if kind == "close" and o.home_price is None and o.home_line is None:
                o = entry["price"]  # older seasons: the single surveyed price
            if o.home_price is None and o.home_line is None:
                continue
            rows.append(_row(g, HISTORY_SOURCE, kind, None, _flip(o) if swapped else o))
    with odds_conn:
        odds_conn.execute("DELETE FROM odds WHERE source = ?", (HISTORY_SOURCE,))
        _insert(odds_conn, rows)
        if db.last_sync(games_conn) is not None:
            set_meta(odds_conn, "history_imported", datetime.now(UTC).isoformat())
    result.games = len(matched)
    result.years = sorted({g.year for g in stored if g.id in matched})
    return result


def download_history(transport: httpx.BaseTransport | None = None) -> bytes:
    """The AusSportsBetting spreadsheet, fetched once."""
    try:
        with httpx.Client(
            headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, transport=transport
        ) as http:
            response = http.get(HISTORY_URL, follow_redirects=True)
            response.raise_for_status()
            return response.content
    except httpx.HTTPStatusError as exc:
        raise OddsError(f"AusSportsBetting returned HTTP {exc.response.status_code}") from exc
    except httpx.HTTPError as exc:
        raise OddsError(f"Could not reach AusSportsBetting: {exc}") from exc


def history_imported(odds_conn: sqlite3.Connection) -> bool:
    """Whether past odds are in. An import that stored nothing doesn't count."""
    stored = odds_conn.execute(
        "SELECT EXISTS (SELECT 1 FROM odds WHERE source = ?)", (HISTORY_SOURCE,)
    ).fetchone()[0]
    return bool(stored) and get_meta(odds_conn, "history_imported") is not None


# --- upcoming games: The Odds API -------------------------------------------


@dataclass
class LiveResult:
    games: int = 0  # upcoming games given a new snapshot
    moved: int = 0  # of those, games whose odds changed since the last snapshot
    tips_changed: int = 0  # of those, games whose favourite changed
    rounds: list[tuple[int, int]] = field(default_factory=list)  # (year, round)
    unmatched: list[str] = field(default_factory=list)
    credits_left: str | None = None


def api_key() -> str | None:
    """The Odds API key: AWFUL_ODDS_API_KEY, else the first line of a
    .the-odds-api-key.txt file in the current folder, else None."""
    value = os.environ.get(API_KEY_ENV_VAR, "").strip()
    if value:
        return value
    try:
        lines = (config.user_file_folder() / API_KEY_FILE).read_text("utf-8-sig").splitlines()
    except OSError, UnicodeDecodeError:
        return None
    return (lines[0].strip() or None) if lines else None


def fetch_live(key: str, transport: httpx.BaseTransport | None = None) -> tuple[list, str | None]:
    """The Odds API's upcoming AFL games, and the credits left this month."""
    if not (key.isascii() and key.isprintable()):  # e.g. pasted with curly quotes
        raise OddsError("Your key for The Odds API has characters no key has; copy it again")
    try:
        with httpx.Client(
            headers={"User-Agent": USER_AGENT, "x-api-key": key},
            timeout=TIMEOUT,
            transport=transport,
        ) as http:
            response = http.get(ODDS_API_URL, params=API_PARAMS)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        why = " (check AWFUL_ODDS_API_KEY)" if status == 401 else ""
        raise OddsError(f"The Odds API returned HTTP {status}{why}") from exc
    except httpx.HTTPError as exc:
        raise OddsError(f"Could not reach The Odds API: {exc}") from exc
    except ValueError as exc:
        raise OddsError("The Odds API returned invalid JSON") from exc
    if not isinstance(data, list):
        raise OddsError("Unexpected response from The Odds API")
    return data, response.headers.get("x-requests-remaining")


def _event_odds(event: dict, home_name: str) -> list[GameOdds]:
    """Each bookmaker's prices for an event, from the API's home team's side."""
    found = []
    for book in event.get("bookmakers", []):
        prices: dict[str, float] = {}
        line = None
        for market in book.get("markets", []):
            for outcome in market.get("outcomes", []):
                if market.get("key") == "h2h":
                    prices[outcome.get("name")] = outcome.get("price")
                elif market.get("key") == "spreads" and outcome.get("name") == home_name:
                    line = outcome.get("point")
        away_name = event.get("away_team")
        home_price = prices.get(home_name) if home_name else None
        away_price = prices.get(away_name) if away_name else None
        if home_price is None and line is None:
            continue
        found.append(GameOdds(home_price, away_price, line, str(book.get("key", "?"))))
    return found


def favourite(o: GameOdds) -> str | None:
    """'home', 'away' or None (level) by price, else by line."""
    if o.home_price and o.away_price and o.home_price != o.away_price:
        return "home" if o.home_price < o.away_price else "away"
    if o.home_line:
        return "home" if o.home_line < 0 else "away"
    return None


def average(odds: list[GameOdds]) -> GameOdds:
    def mean(values: list[float | None]) -> float | None:
        known = [v for v in values if v is not None]
        return sum(known) / len(known) if known else None

    return GameOdds(
        mean([o.home_price for o in odds]),
        mean([o.away_price for o in odds]),
        mean([o.home_line for o in odds]),
        "average",
    )


def store_live(
    odds_conn: sqlite3.Connection,
    games_conn: sqlite3.Connection,
    events: list[dict],
    *,
    now: datetime | None = None,
) -> LiveResult:
    """Add a snapshot for every event that matches a stored game not yet started."""
    from awful import db

    now = now or datetime.now(UTC)
    fetched = int(now.timestamp())
    resolve = team_resolver(db.teams(games_conn))
    upcoming = db.games_where(
        games_conn,
        "SELECT * FROM games WHERE complete < 100 AND start_unix > ? AND hteam_id IS NOT NULL",
        (fetched,),
    )
    result = LiveResult()
    rows: list[dict[str, Any]] = []
    rounds = set()
    for event in events:
        home_name, away_name = event.get("home_team", ""), event.get("away_team", "")
        home, away = resolve(home_name), resolve(away_name)
        try:
            start = datetime.fromisoformat(str(event.get("commence_time")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if start <= now:
            continue  # started: odds for games in play aren't wanted
        found = (
            None
            if home is None or away is None
            else _find_game(upcoming, home, away, start.astimezone(MELBOURNE).date())
        )
        if found is None:
            result.unmatched.append(f"{start.date()} {home_name} v {away_name}")
            continue
        g, swapped = found
        books = [_flip(o) if swapped else o for o in _event_odds(event, home_name)]
        if not books:
            continue
        previous = latest_live(odds_conn, g.id)
        new = average(books)
        result.games += 1
        rounds.add((g.year, g.round))
        if previous is not None:
            if (previous.home_price, previous.away_price, previous.home_line) != (
                new.home_price,
                new.away_price,
                new.home_line,
            ):
                result.moved += 1
            if favourite(previous) != favourite(new):
                result.tips_changed += 1
        rows.extend(_row(g, LIVE_SOURCE, "live", fetched, o) for o in books)
    with odds_conn:
        _insert(odds_conn, rows)
        set_meta(odds_conn, "last_live", now.isoformat())
    result.rounds = sorted(rounds)
    return result


def latest_live(
    odds_conn: sqlite3.Connection, game_id: int, before: int | None = None
) -> GameOdds | None:
    """The bookmakers' average in the latest live snapshot for a game (taken before
    `before`, a Unix time, if given)."""
    sql = "SELECT MAX(fetched_unix) FROM odds WHERE game_id = ? AND kind = 'live'"
    params: tuple = (game_id,)
    if before is not None:
        sql += " AND fetched_unix < ?"
        params += (before,)
    fetched = odds_conn.execute(sql, params).fetchone()[0]
    if fetched is None:
        return None
    rows = odds_conn.execute(
        "SELECT home_price, away_price, home_line, bookmaker FROM odds"
        " WHERE game_id = ? AND kind = 'live' AND fetched_unix = ?",
        (game_id, fetched),
    ).fetchall()
    return average([GameOdds(*r) for r in rows])


def snapshots(odds_conn: sqlite3.Connection) -> int:
    """How many live snapshots (runs that stored something) there are."""
    return odds_conn.execute(
        "SELECT COUNT(DISTINCT fetched_unix) FROM odds WHERE kind = 'live'"
    ).fetchone()[0]


def describe_rounds(rounds: list[tuple[int, int]]) -> str:
    """'Round 5', 'Rounds 5–6', or with years when they differ."""
    if not rounds:
        return ""
    numbers = sorted({r for _, r in rounds})
    label = f"Round {numbers[0]}" if len(numbers) == 1 else f"Rounds {numbers[0]}–{numbers[-1]}"
    years = sorted({y for y, _ in rounds})
    return f"{years[0]} {label}" if len(years) == 1 else label
