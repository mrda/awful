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

from awful import db, gauntlet, teams
from awful.engines import (
    Engine,
    Prediction,
    consensus,
    consensus_weights,
    load_engines,
    predict_games,
    round_start,
)
from awful.engines.base import CLOSE_MARGIN, HOME_ADJUSTMENT, MARGIN_SCALE, Matchup
from awful.engines.tipping_odds import SHORT_PRICE, TippingOddsEngine, find_odds_engine
from awful.ladder import DRAW_POINTS, WIN_POINTS, ladder
from awful.matchup import Form, Result, form, ladders
from awful.predicted import ladder_after
from awful.queries import Record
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
    tipped_label,
)
from awful.rounds import get_round, round_to_show
from awful.squiggle import Game, Team
from awful.streak import odds_out_of_date, odds_timing
from awful.streak_run import game_minutes, games_needed, short_favourite, streak_run
from awful.team_results import TeamRound
from awful.team_results import team_results as team_season_rounds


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
    conn = None
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error as exc:
        if conn is not None:
            conn.close()
        raise ApiError(503, f"The database couldn't be read: {exc}.") from exc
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


def _record(record: Record) -> dict:
    rate = record.win_rate
    return {
        "wins": record.wins,
        "losses": record.losses,
        "draws": record.draws,
        "played": record.played,
        "win_rate": None if rate is None else 100 * rate,  # the page rounds it
    }


def _form(f: Form, game: Game, teams: dict[int, Team], ladder_size: int) -> dict:
    """A team's form going into a game, for its pop-up (SPEC R46)."""

    def team(team_id: int) -> dict | None:
        t = teams.get(team_id)
        return _team(TeamInfo(t.id, t.name, t.abbrev)) if t else None

    def result(r: Result) -> dict:
        return {
            "year": r.game.year,
            "round": r.game.roundname,
            "venue": r.game.venue,
            "opponent": team(r.opponent_id),
            "points_for": r.points_for,
            "points_against": r.points_against,
            # Goals and behinds, each [goals, behinds] or None when unknown.
            "shots_for": list(r.shots_for) if r.shots_for else None,
            "shots_against": list(r.shots_against) if r.shots_against else None,
            "result": r.result,
        }

    entry = f.ladder
    if game.is_final:
        ladder_label = "Final home-and-away ladder"
    else:
        ladder_label = "Before " + (
            game.roundname if game.roundname.startswith("Round") else f"the {game.roundname}"
        )
    return {
        "opponent": team(f.opponent_id),
        "against": _record(f.against),
        "ground": _record(f.ground),
        "recent": [result(r) for r in f.recent],
        "meetings": [result(r) for r in f.meetings],
        "season_only": f.season_only,
        "ladder": None
        if entry is None
        else {
            "position": entry.position,
            "of": ladder_size,
            "played": entry.played,
            "wins": entry.wins,
            "losses": entry.losses,
            "draws": entry.draws,
            "points": entry.points,
            "percentage": round(entry.percentage, 1) if entry.points_against else None,
        },
        "ladder_label": ladder_label,
    }


def _score(game: Game) -> dict:
    """Each team's points, and its goals and behinds when known (None otherwise)."""
    return {
        "home": game.hscore,
        "away": game.ascore,
        "home_goals": game.hgoals,
        "home_behinds": game.hbehinds,
        "away_goals": game.agoals,
        "away_behinds": game.abehinds,
    }


def _game(info: GameInfo, forms: dict[str, dict] | None = None) -> dict:
    game: Game = info.game
    scored = info.status != "upcoming"
    return {
        "form": forms,
        "id": game.id,
        "status": info.status,
        "start": game.start.isoformat() if info.confirmed else None,
        # e.g. "Wed 17 Mar, 2027"
        "day": f"{info.day}, {local_start(game).year}" if info.confirmed else info.day,
        "time": info.time,
        "venue": game.venue,
        "home": _team(info.home),
        "away": _team(info.away),
        "score": _score(game) if scored else None,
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
                "note": line.note,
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
        # For the Consensus dialog (R47): the saved weights, and the constants the page
        # needs to work out the consensus as awful.engines.base.consensus does.
        "weights": consensus_weights(conn),
        # Whether there are betting odds: the round view's Streak button needs them.
        "odds": TippingOddsEngine.available(conn),
        "short_price": SHORT_PRICE,
        "consensus": {
            "margin_scale": MARGIN_SCALE,
            "home_adjustment": HOME_ADJUSTMENT,
            "close_margin": CLOSE_MARGIN,
        },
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
            "best_streak": r.best_streak,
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
    best = db.best_tipping(conn)  # the best anyone tipped (R55); None if we don't know
    return {
        "seasons": [
            {**row(r), "top": top(r.year), "best_tipping": best.get(r.year)} for r in seasons
        ],
        "total": None
        if overall is None
        else {k: v for k, v in row(overall).items() if k != "year"},
    }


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
    after = ladder_after(conn, year, number, rnd.games, engines, predictions)
    predicted, entries = after.predicted, after.entries
    label = after_label(rnd.name) + (tipped_label(after.tipped) if predicted else "")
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
    return {
        "year": year,
        "number": number,
        "label": label,
        "after": after_label(rnd.name),  # the label without the tipped count (R47)
        "predicted": predicted,
        "rows": rows,
    }


def tips(
    conn: sqlite3.Connection,
    engines: list[Engine] | None = None,
    predictions: dict[int, dict[int, dict[str, Prediction]]] | None = None,
) -> dict:
    """Every engine's tip for every stored home-and-away game, compactly (SPEC R47).

    The page works out the consensus from these with the reader's own weights, for the
    season tally, the predicted ladder and Tipping Results. Each game is
    [id, year, round, home id, away id, home score, away score, played, tips, short,
    start, minutes], with a tip
    per engine (in `engines` order): null if it abstained, else [1 if it tips the home
    team else 0, margin or null], with margins precise enough (to a millionth) that tied
    votes are decided as awful decides them. `short` is 1 if the bookmakers' favourite is
    short enough for Streak (R54), else 0. `start` is in Unix seconds and `minutes`
    how long a played game took. Games are in start order. `predictions`
    (year -> season_predictions) saves predicting again.
    """
    if engines is None:
        engines = load_engines(conn)
    names = [e.name for e in engines]
    odds_engine = find_odds_engine(engines)
    games, seasons = [], {}
    for year in db.stored_years(conn):
        season = [g for g in db.season_games(conn, year) if not g.is_final]
        if not season:
            continue
        seasons[str(year)] = {
            "in_progress": any(not g.is_complete for g in season),
            "last_round": max(g.round for g in season),
        }
        known = (predictions or {}).get(year) or season_predictions(conn, year, engines)
        for g in season:
            if g.hteam_id is None or g.ateam_id is None:
                continue
            made = known.get(g.id, {})
            row = []
            for name in names:
                p = made.get(name)
                margin = None if p is None or p.margin is None else round(p.margin, 6)
                row.append(None if p is None else [int(p.winner_id == g.hteam_id), margin])
            games.append(
                [
                    g.id,
                    g.year,
                    g.round,
                    g.hteam_id,
                    g.ateam_id,
                    g.hscore,
                    g.ascore,
                    g.is_complete,
                    row,
                    int(short_favourite(odds_engine, g)),
                    int(g.start.timestamp()),
                    game_minutes(g) if g.is_complete else None,
                ]
            )
    return {
        "engines": names,
        "points": {"win": WIN_POINTS, "draw": DRAW_POINTS},  # for the predicted ladder
        "seasons": seasons,
        "teams": {str(t.id): _team(TeamInfo(t.id, t.name, t.abbrev)) for t in db.teams(conn)},
        "games": games,
    }


def gauntlet_season(
    conn: sqlite3.Connection, year: int, engines: list[Engine] | None = None
) -> dict:
    """What the Gauntlet pop-up needs to pick `year`'s teams (SPEC R56).

    The page does the picking, as awful.gauntlet does.
    """
    season = gauntlet.season(conn, year, engines)
    if season is None:
        raise ApiError(404, f"No {year} season in the local data.")
    teams = {t.id: t for t in db.teams(conn)}
    return {
        "year": year,
        "odds": season.with_odds,
        "slope": gauntlet.SLOPE,
        "start": season.start,  # these two are positions in "rounds"
        "current": season.current,
        "teams": [
            _team(TeamInfo(t.id, t.name, t.abbrev))
            for t in (teams[team_id] for team_id in season.team_ids)
        ],
        "rounds": [
            {
                "number": r.number,
                "name": r.name,
                "ratings": {str(t): rating for t, rating in r.ratings.items()},
                "games": [
                    {
                        "home": f.game.hteam_id,
                        "away": f.game.ateam_id,
                        "venue": f.game.venue,
                        "edge": f.edge,
                        "chance": f.chance,
                        "scores": [f.game.hscore, f.game.ascore] if f.game.is_complete else None,
                    }
                    for f in r.fixtures
                ],
            }
            for r in season.rounds
        ],
    }


def team_results(
    conn: sqlite3.Connection,
    year: int,
    engines: list[Engine] | None = None,
    predictions: dict[int, dict[str, Prediction]] | None = None,
) -> dict:
    """Every team's home-and-away season in `year`, round by round (SPEC R51).

    For each team and round: the game (None for a bye), its score once under way, the
    consensus tip, and the team's ladder position after the round (`predicted` until
    every game of the round is played). `engines` and `predictions` work as for
    round_detail.
    """
    if year not in db.stored_years(conn):
        raise ApiError(404, f"No {year} season in the local data.")
    seasons = team_season_rounds(conn, year, engines, predictions)
    by_id = {t.id: t for t in db.teams(conn)}

    def info(team_id: int | None) -> dict | None:
        team = by_id.get(team_id) if team_id is not None else None
        return None if team is None else _team(TeamInfo(team.id, team.name, team.abbrev))

    def _round_tip(r: TeamRound, winner: dict | None) -> dict:
        assert r.tip is not None
        return {"winner": winner, "margin": r.tip.margin, "correct": r.correct}

    def row(r: TeamRound) -> dict:
        g = r.game
        game = None
        if g is not None:
            game = {
                "id": g.id,
                "status": r.status,
                "home": info(g.hteam_id),
                "away": info(g.ateam_id),
                "score": _score(g) if r.status != "upcoming" else None,
                "consensus": None if r.tip is None else _round_tip(r, info(r.tip.winner_id)),
            }
        return {
            "number": r.number,
            "name": r.name,
            "position": r.position,
            "predicted": r.predicted,
            "game": game,
        }

    return {
        "year": year,
        "teams": [info(t.id) for t in seasons.teams],
        "rows": {str(t): [row(r) for r in rows] for t, rows in seasons.rounds.items()},
    }


def explanations(engines: list[Engine]) -> dict:
    """Each engine's "awful engines explain" text, as [heading, text] rows."""
    return {e.name: [list(row) for row in e.explanation] for e in engines}


def season_predictions(
    conn: sqlite3.Connection, year: int, engines: list[Engine]
) -> dict[int, dict[str, Prediction]]:
    """Every engine's tip for every home-and-away game of `year`, for round_detail."""
    return predict_games(engines, [g for g in db.season_games(conn, year) if not g.is_final])


def _forms(conn, game: Game, teams: dict[int, Team], ladder_at) -> dict[str, dict] | None:
    """Each team's form going into `game`, keyed "home" and "away"; None until both are known."""
    if game.hteam_id is None or game.ateam_id is None:
        return None
    size = len(ladder_at(game.year, game.round - 1))
    return {
        side: _form(form(conn, game, team_id, ladder_at), game, teams, size)
        for side, team_id in (("home", game.hteam_id), ("away", game.ateam_id))
    }


def _odds(engines: list[Engine], game: Game) -> dict | None:
    """The betting odds Tipping Odds used for a game (home and away prices), if any."""
    engine = find_odds_engine(engines)
    if engine is None or game.hteam_id is None or game.ateam_id is None:
        return None
    o = engine.odds_for(Matchup.from_game(game))
    if o is None or not o.home_price or not o.away_price:
        return None
    return {"home": round(o.home_price, 2), "away": round(o.away_price, 2)}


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
    streak_games = games_needed(season, rnd.games)
    wanted = {g.id: g for g in rnd.games + season_games_to(season, number) + streak_games}
    needed = [g for g in wanted.values() if g.id not in known]
    predictions = {**known, **predict_games(engines, needed)}
    info: RoundInfo = round_info(rnd, teams, predictions, names, weights, season_games=season)
    ladder_at = ladders(conn)
    # Each round of the running tally uses the weights in force when it started (R40).
    by_round = _round_weights(conn, season)
    score = season_score(
        season, number, teams, predictions, names, weights, round_weights=by_round.get
    )
    run = streak_run(
        streak_games,
        lambda g: consensus(g.hteam_id or 0, predictions.get(g.id, {}), by_round[g.round]),
        find_odds_engine(engines),
    )
    return {
        "year": info.year,
        "number": info.number,
        "name": info.name,
        "span": info.span,
        "played": info.played,
        "total": info.total,
        "games": [
            _game(g, _forms(conn, g.game, teams, ladder_at)) | {"odds": _odds(engines, g.game)}
            for g in info.games
        ],
        "records_since": min(db.stored_years(conn)),
        "tally": [asdict(t) for t in info.tally],
        "resting": [_team(t) for t in info.resting],
        "season": asdict(score) if score else None,
        # Streak's running total as of this round, and its free hits here (R54).
        "streak": {
            "total": run.as_of(rnd.games),
            "free_hits": [g.id for g in rnd.games if g.id in run.free_hits],
        },
        "explanations": explanations(engines),
        # odds.db needs `awful update-odds` for this round (the Streak pop-up says so).
        "odds_stale": odds_out_of_date(conn, rnd),
        # Whether `awful update-odds` can fetch odds for this round: past, due or early.
        "odds_timing": odds_timing(rnd),
    }
