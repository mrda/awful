# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The "Tipping Odds" engine: tip the bookmakers' favourite (SPEC R53)."""

from __future__ import annotations

import math
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from awful import odds
from awful.engines.base import Engine, Matchup, Prediction, register

# Points per unit of log-odds, for turning a price into a margin when there's no line.
# Fitted to the closing lines and prices of 2017-2026.
PRICE_MARGIN_SCALE = 21.0
# Prices at or under this are short: shown in bold beside the engine's name, and the
# longest favourite Streak lists (R54). Over 2017-2026 (home-and-away, closing odds), 90%
# of the games Streak picked at this limit were tipped correctly, against 85% at $1.35.
SHORT_PRICE = 1.20
# Level odds: tip the listed home team by the smallest margin.
LEVEL_MARGIN = 1.0


def database_file(conn: sqlite3.Connection) -> Path | None:
    """The file behind a connection's main database, if it has one."""
    for row in conn.execute("PRAGMA database_list"):
        if row[1] == "main" and row[2]:
            return Path(row[2])
    return None


def odds_note(o: odds.GameOdds) -> str | None:
    """The odds as shown beside the engine's name: home price v away price, else the
    home team's line."""
    if o.home_price and o.away_price:
        return f"${o.home_price:.2f} v ${o.away_price:.2f}"
    if o.home_line is not None:
        return f"line {o.home_line:+g}".replace("-", "−")
    return None


def note_parts(note: str) -> list[tuple[str, bool]]:
    """A note split into (text, short) pieces: each price of SHORT_PRICE or less, as
    shown (to the cent), is a short piece, to be drawn in bold."""
    parts: list[tuple[str, bool]] = []
    last = 0
    for match in re.finditer(r"\$(\d+\.\d\d)", note):
        if float(match.group(1)) <= SHORT_PRICE:
            parts += [(note[last : match.start()], False), (match.group(0), True)]
            last = match.end()
    parts.append((note[last:], False))
    return [(text, short) for text, short in parts if text]


def home_probability(o: odds.GameOdds) -> float | None:
    """The home team's chance of winning implied by the prices, overround removed."""
    if not o.home_price or not o.away_price:
        return None
    home, away = 1 / o.home_price, 1 / o.away_price
    return home / (home + away)


@register
class TippingOddsEngine(Engine):
    name = "Tipping Odds"
    default_weight = 0
    description = (
        "Tips the bookmakers' favourite, by the line. Uses the latest odds fetched with "
        "awful update-odds before the game; abstains on games with no odds."
    )
    explanation = (
        ("Idea", "The betting market already weighs everything: follow it."),
        (
            "Odds",
            "The latest odds fetched with awful update-odds before the bounce, averaged "
            "across bookmakers (kept in odds.db). Running it again later in the round can "
            "change the tip. Past seasons use each game's closing odds (kept in "
            "odds-historical.db).",
        ),
        (
            "Tips",
            "The team with the shorter head-to-head price, by the line (the start the "
            "bookmakers give the other team). Without a line, the margin comes from the "
            "prices.",
        ),
        ("None", "Games without odds get no tip from this engine."),
    )

    # Which historical odds to use for past games: "close" (just before the bounce) or
    # "open" (early in the round).
    historical = "close"

    @classmethod
    def available(cls, conn: sqlite3.Connection) -> bool:
        """Only with odds: an odds database beside the games holding at least one row."""
        game_db = database_file(conn)
        if game_db is None:
            return False
        for path in (odds.historical_db_path(game_db), odds.odds_db_path(game_db)):
            if not path.exists():
                continue
            try:
                with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as o:
                    if o.execute("SELECT 1 FROM odds LIMIT 1").fetchone():
                        return True
            except sqlite3.Error:
                continue
        return False

    def __init__(self, conn: sqlite3.Connection) -> None:
        super().__init__(conn)
        # (year, round, home, away) -> rows; loaded once from both odds databases beside
        # the games: odds-historical.db (past seasons) and odds.db (live snapshots).
        self._rows: dict[tuple[int, int, int, int], list[sqlite3.Row]] = {}
        self._games: dict[int, list[sqlite3.Row]] = {}  # the same rows by game id
        game_db = database_file(conn)
        if game_db is None:
            return
        for path in (odds.historical_db_path(game_db), odds.odds_db_path(game_db)):
            self._load(path)

    def _load(self, path: Path) -> None:
        if not path.exists():
            return
        try:
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as o:
                o.row_factory = sqlite3.Row
                rows = o.execute("SELECT * FROM odds").fetchall()
        except sqlite3.Error:
            return  # an unreadable odds database: its odds are skipped, rather than no awful
        for row in rows:
            key = (row["year"], row["round"], row["home_id"], row["away_id"])
            self._rows.setdefault(key, []).append(row)
            self._games.setdefault(row["game_id"], []).append(row)

    def odds_for(self, matchup: Matchup) -> odds.GameOdds | None:
        """The odds this engine uses for a game: the bookmakers' average in the latest
        live snapshot before the bounce, else the game's historical odds."""
        teams = (matchup.home_id, matchup.away_id)
        # By game first, as it may have moved to another round since its odds were fetched.
        rows = [
            r
            for r in self._games.get(matchup.game_id or 0, [])
            if (r["home_id"], r["away_id"]) == teams
        ] or self._rows.get((matchup.year, matchup.round, *teams))
        if not rows:
            return None
        start = matchup.start.timestamp()
        live = [r for r in rows if r["kind"] == "live" and r["fetched_unix"] < start]
        if live:
            latest = max(r["fetched_unix"] for r in live)
            return odds.average(
                [
                    odds.GameOdds(r["home_price"], r["away_price"], r["home_line"], r["bookmaker"])
                    for r in live
                    if r["fetched_unix"] == latest
                ]
            )
        past = [r for r in rows if r["kind"] == self.historical]
        if not past:
            return None
        r = past[0]
        return odds.GameOdds(r["home_price"], r["away_price"], r["home_line"], r["bookmaker"])

    def predict(self, matchup: Matchup) -> Prediction | None:
        o = self.odds_for(matchup)
        if o is None:
            return None
        p_home = home_probability(o)
        favourite = odds.favourite(o)
        note = odds_note(o)
        if favourite is None:
            return Prediction(matchup.home_id, confidence=0.5, margin=LEVEL_MARGIN, note=note)
        home = favourite == "home"
        winner = matchup.home_id if home else matchup.away_id
        confidence = None if p_home is None else (p_home if home else 1 - p_home)
        if o.home_line is not None and (o.home_line < 0) == home and o.home_line != 0:
            margin = abs(o.home_line)
        elif confidence is not None and 0.5 < confidence < 1:
            margin = PRICE_MARGIN_SCALE * math.log(confidence / (1 - confidence))
        else:
            margin = LEVEL_MARGIN
        return Prediction(
            winner, confidence=confidence, margin=max(LEVEL_MARGIN, margin), note=note
        )


def find_odds_engine(engines: list[Engine]) -> TippingOddsEngine | None:
    """The Tipping Odds engine among `engines`, if it's there (it needs odds)."""
    for engine in engines:
        if isinstance(engine, TippingOddsEngine):
            return engine
    return None
