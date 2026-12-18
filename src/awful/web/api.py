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
from awful.engines import (
    Engine,
    Prediction,
    consensus,
    consensus_weights,
    load_engines,
    predict_games,
    round_start,
)
from awful.ladder import ladder
from awful.results import SeasonResult, round_weights, season_results, total
from awful.roundinfo import (
    GameInfo,
    RoundInfo,
    TeamInfo,
    Tip,
    after_label,
    display_name,
    local_start,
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
        "day": f"{info.day}, {local_start(game).year}",  # e.g. "Wed 17 Mar, 2027"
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


_round_weights = round_weights


def results(conn: sqlite3.Connection, engines: list[Engine] | None = None) -> dict:
    """awful's tipping record, season by season, newest first, and in all (SPEC R44)."""

    def row(r: SeasonResult) -> dict:
        return {
            "year": r.year,
            "correct": r.correct,
            "games": r.games,
            "percentage": round(r.percentage, 1),
            "in_progress": r.in_progress,
        }

    def top(year: int) -> dict | None:
        """The team on top of the home-and-away ladder: as it finished, or for now."""
        leader = next(iter(ladder(conn, year)), None)
        if leader is None or not leader.played:
            return None
        abbrevs = {t.id: t.abbrev for t in db.teams(conn)}
        info = TeamInfo(leader.team_id, leader.team, abbrevs.get(leader.team_id, ""))
        return {
            "team": _team(info),
            "wins": leader.wins,
            "draws": leader.draws,
            "played": leader.played,
        }

    seasons = season_results(conn, engines)
    overall = total(seasons)
    return {
        "seasons": [{**row(r), "top": top(r.year)} for r in seasons],
        "total": None
        if overall is None
        else {k: v for k, v in row(overall).items() if k != "year"},
    }


def _consensus_tips(
    conn: sqlite3.Connection,
    games: list[Game],
    engines: list[Engine] | None,
    predictions: dict[int, dict[str, Prediction]] | None,
    weights: dict[int, dict[str, float]],
) -> dict[int, tuple[int, float | None]]:
    """The consensus's tip for each of `games`: game id -> (winning team id, margin), each
    with `weights[its round]`."""
    games = [g for g in games if g.hteam_id is not None and g.ateam_id is not None]
    known = predictions or {}
    needed = [g for g in games if g.id not in known]
    if needed:
        known = {**known, **predict_games(engines or load_engines(conn), needed)}
    winners = {}
    for game in games:
        tip = consensus(game.hteam_id, known.get(game.id, {}), weights[game.round])
        if tip is not None:
            winners[game.id] = (tip.winner_id, tip.margin)
    return winners


def ladder_detail(
    conn: sqlite3.Connection,
    year: int,
    number: int,
    engines: list[Engine] | None = None,
    predictions: dict[int, dict[str, Prediction]] | None = None,
) -> dict:
    """The premiership table after round `number` (SPEC R25, R36).

    Once every game of the round is played it is the table as it stood then, the same as
    `awful ladder`. Before that it is predicted: games still to play up to and including
    this round count as the consensus tips them, and there are no scores, so no points
    for, against or percentage. `engines` and `predictions` work as for round_detail.
    """
    if year not in db.stored_years(conn):
        raise ApiError(404, f"No {year} season in the local data.")
    rnd = get_round(conn, year, number)
    if rnd is None:
        raise ApiError(404, f"No {year} round {number} in the local data.")
    abbrevs = {t.id: t.abbrev for t in db.teams(conn)}
    predicted = any(not g.is_complete for g in rnd.games)
    if predicted:
        season = db.season_games(conn, year)
        to_play = [g for g in season if not g.is_final and g.round <= number and not g.is_complete]
        tips = _consensus_tips(conn, to_play, engines, predictions, _round_weights(conn, season))
        entries = ladder(conn, year, number, predicted=tips)
        tipped = len(tips)
        label = (
            f"{after_label(rnd.name)} · {tipped} game{'s' if tipped != 1 else ''} tipped by awful"
        )
    else:
        entries = ladder(conn, year, number)
        label = after_label(rnd.name)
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
                "points_for": None if predicted else e.points_for,
                "points_against": None if predicted else e.points_against,
                "percentage": round(e.percentage, 1)
                if not predicted and e.played and e.points_against
                else None,
                "points": e.points,
            }
        )
    return {"year": year, "number": number, "label": label, "predicted": predicted, "rows": rows}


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
    weights = consensus_weights(conn, at=round_start(rnd.games))
    teams = {t.id: t for t in db.teams(conn)}
    season = db.season_games(conn, year)
    known = predictions or {}
    needed = [g for g in rnd.games + season_games_to(season, number) if g.id not in known]
    predictions = {**known, **predict_games(engines, needed)}
    info: RoundInfo = round_info(rnd, teams, predictions, names, weights, season_games=season)
    # Each round of the running tally uses the weights in force when it started (R40).
    by_round = _round_weights(conn, season)
    score = season_score(
        season, number, teams, predictions, names, weights, round_weights=by_round.get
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
        "resting": [_team(t) for t in info.resting],
        "season": asdict(score) if score else None,
        "explanations": explanations(engines),
    }
