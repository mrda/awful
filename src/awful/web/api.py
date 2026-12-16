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
from awful.engines import Engine, Prediction, consensus_weights, load_engines, predict_games
from awful.ladder import ladder
from awful.roundinfo import (
    GameInfo,
    RoundInfo,
    TeamInfo,
    Tip,
    after_label,
    display_name,
    games_still_to_play,
    round_info,
    season_games_to,
    season_score,
)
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
        "colours": list(badge),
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


def ladder_detail(conn: sqlite3.Connection, year: int, number: int) -> dict:
    """The premiership table after round `number` (SPEC R25, R36): the same as `awful ladder`."""
    if year not in db.stored_years(conn):
        raise ApiError(404, f"No {year} season in the local data.")
    rnd = get_round(conn, year, number)
    if rnd is None:
        raise ApiError(404, f"No {year} round {number} in the local data.")
    abbrevs = {t.id: t.abbrev for t in db.teams(conn)}
    # Before any game this season is played, show last season's final table (as `awful ladder`).
    played_so_far = any(
        g.is_complete for g in db.season_games(conn, year) if not g.is_final and g.round <= number
    )
    if not played_so_far and db.season_games(conn, year - 1):
        shown, entries = year - 1, ladder(conn, year - 1)
        label = f"final · {year} season yet to start"
    else:
        shown, entries = year, ladder(conn, year, number)
        label = after_label(rnd.name) + games_still_to_play(rnd.games)
    rows = []
    for e in entries:
        rows.append(
            {
                "position": e.position,
                "team": _team(TeamInfo(e.team_id, e.team, abbrevs.get(e.team_id, ""))),
                "played": e.played,
                "wins": e.wins,
                "losses": e.losses,
                "draws": e.draws,
                "points_for": e.points_for,
                "points_against": e.points_against,
                "percentage": round(e.percentage, 1) if e.played and e.points_against else None,
                "points": e.points,
            }
        )
    return {"year": shown, "number": number, "label": label, "rows": rows}


def explanations(engines: list[Engine]) -> dict:
    """Each engine's "awful engines explain" text, as [heading, text] rows."""
    return {e.name: [list(row) for row in e.explanation] for e in engines}


def season_predictions(
    conn: sqlite3.Connection, year: int, engines: list[Engine]
) -> dict[int, dict[str, Prediction]]:
    """Every engine's tip for every home-and-away game of `year`, for round_detail."""
    return predict_games(engines, [g for g in db.season_games(conn, year) if not g.is_final])


def round_detail(
    conn: sqlite3.Connection,
    year: int,
    number: int,
    engines: list[Engine] | None = None,
    predictions: dict[int, dict[str, Prediction]] | None = None,
) -> dict:
    """One round: its games, the engines' tips, the round tally and the season's tally.

    A caller that shows many rounds (awful static) can load `engines` once and pass the
    season's `predictions` (from season_predictions) rather than have them worked out again.
    """
    if year not in db.stored_years(conn):
        raise ApiError(404, f"No {year} season in the local data.")
    rnd = get_round(conn, year, number)
    if rnd is None:
        raise ApiError(404, f"No {year} round {number} in the local data.")
    if engines is None:
        engines = load_engines(conn)
    names = [e.name for e in engines]
    weights = consensus_weights(conn)
    teams = {t.id: t for t in db.teams(conn)}
    season = db.season_games(conn, year)
    known = predictions or {}
    needed = [g for g in rnd.games + season_games_to(season, number) if g.id not in known]
    predictions = {**known, **predict_games(engines, needed)}
    info: RoundInfo = round_info(rnd, teams, predictions, names, weights, season_games=season)
    score = season_score(season, number, teams, predictions, names, weights)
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
        "resting": [_team(t) for t in info.resting],
        "season": asdict(score) if score else None,
        "explanations": explanations(engines),
    }
