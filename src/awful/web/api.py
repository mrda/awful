# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Read-only JSON for the web front end (SPEC R30–R33, R35).

Every function takes an open read-only connection and returns plain Python data, so the
server can be tested without HTTP. Nothing here writes to the database or syncs.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict
from pathlib import Path

from awful import db, teams
from awful.engines import consensus, consensus_weights, load_engines, predict_games
from awful.roundinfo import GameInfo, RoundInfo, TeamInfo, Tip, display_name, round_info
from awful.rounds import get_round, round_to_show
from awful.squiggle import Game


class ApiError(Exception):
    """A request the API can't answer; `status` is the HTTP status to send."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def open_readonly(path: Path) -> sqlite3.Connection:
    """Open the database without creating or migrating it (the CLI owns both)."""
    if not path.exists():
        raise ApiError(503, "No database yet. Run awful update (or ./setup.sh) first.")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != db.SCHEMA_VERSION:
        conn.close()
        raise ApiError(503, "The database is from an older awful. Run awful update first.")
    return conn


def _team(info: TeamInfo | None) -> dict | None:
    if info is None:
        return None
    badge = teams.colours(info.name)
    return {
        **asdict(info),
        "display": display_name(info.name),
        "colours": {"background": badge.background, "text": badge.text, "accent": badge.accent},
    }


def _tip(tip: Tip | None) -> dict | None:
    if tip is None:
        return None
    return {
        "winner": _team(tip.winner),
        "margin": tip.margin,
        "correct": tip.correct,
        "share": tip.share,
    }


def _game(info: GameInfo) -> dict:
    game: Game = info.game
    scored = info.status != "upcoming"
    return {
        "id": game.id,
        "status": info.status,
        "start": game.start.isoformat(),
        "day": info.day,
        "time": info.time,
        "venue": game.venue,
        "home": _team(info.home),
        "away": _team(info.away),
        "score": {"home": game.hscore, "away": game.ascore} if scored else None,
        "winner": _team(info.winner),
        "is_draw": info.is_draw,
        "margin": info.margin,
        "consensus": _tip(info.consensus),
        "consensus_support": info.consensus_support,
        "engines": [
            {
                "name": line.name,
                "weight": line.weight,
                "abstained": line.tip is None,
                "tip": _tip(line.tip),
            }
            for line in info.engines
        ],
    }


def _season_tally(conn: sqlite3.Connection, year: int, number: int) -> dict:
    """The consensus's correct tips in `year`'s completed home-and-away games up to and
    including round `number` (SPEC R35). Draws count as correct."""
    games = [
        g
        for g in db.season_games(conn, year)
        if not g.is_final and g.round <= number and g.is_complete
    ]
    engines = load_engines(conn)
    weights = consensus_weights(conn)
    predictions = predict_games(engines, games)
    correct = tipped = 0
    for game in games:
        tips = predictions.get(game.id, {})
        combined = consensus(game.hteam_id, tips, weights) if game.hteam_id is not None else None
        if combined is not None:
            tipped += 1
            correct += bool(combined.is_correct(game))
    return {"correct": correct, "tipped": tipped}


def seasons(conn: sqlite3.Connection) -> dict:
    """Stored seasons, each with its rounds, and the round to open on (R5, R31)."""
    years = []
    for year in db.stored_years(conn):
        rows = conn.execute(
            "SELECT round, MIN(roundname) AS name, COUNT(*) AS total,"
            " SUM(complete = 100) AS played FROM games"
            " WHERE year = ? AND is_final = 0 GROUP BY round ORDER BY round",
            (year,),
        ).fetchall()
        years.append(
            {
                "year": year,
                "rounds": [
                    {
                        "number": r["round"],
                        "name": r["name"],
                        "played": r["played"],
                        "total": r["total"],
                    }
                    for r in rows
                ],
            }
        )
    opening = round_to_show(conn)
    return {
        "seasons": years,
        "default": {"year": opening.year, "number": opening.number} if opening else None,
    }


def round_detail(conn: sqlite3.Connection, year: int, number: int) -> dict:
    """One round: its games, the engines' tips, the round tally and the season tally."""
    if year not in db.stored_years(conn):
        raise ApiError(404, f"No {year} season in the local data.")
    rnd = get_round(conn, year, number)
    if rnd is None:
        raise ApiError(404, f"No {year} round {number} in the local data.")
    engines = load_engines(conn)
    names = [e.name for e in engines]
    weights = consensus_weights(conn)
    predictions = predict_games(engines, rnd.games)
    info: RoundInfo = round_info(
        rnd, {t.id: t for t in db.teams(conn)}, predictions, names, weights
    )
    return {
        "year": info.year,
        "number": info.number,
        "name": info.name,
        "off_season": info.off_season,
        "span": info.span,
        "played": info.played,
        "total": info.total,
        "games": [_game(g) for g in info.games],
        "tally": [asdict(t) for t in info.tally],
        "season_tally": _season_tally(conn, year, number),
    }
