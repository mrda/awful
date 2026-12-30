# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Streak: a round's safest games (SPEC R54), for `awful streak` and the web page.

With betting odds, a game is listed when awful is at least STREAK_SUPPORT sure of it and
the bookmakers' favourite is at SHORT_PRICE or shorter. Without odds, only games awful is
100% sure of are listed. "Sure" is the consensus's share of the engine weight, as shown
(rounded to a whole percentage), exactly as the web page's Streak pop-up decides. A free
hit (awful.streak_run) is listed too, however unsure awful is of it.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from awful import db, odds
from awful.engines import (
    Matchup,
    consensus,
    consensus_weights,
    load_engines,
    predict_games,
    round_start,
)
from awful.engines.tipping_odds import database_file, find_odds_engine
from awful.odds import GameOdds
from awful.results import round_weights
from awful.roundinfo import GameInfo, round_info
from awful.rounds import Round
from awful.streak_run import (
    games_needed,
    is_safe,
    short_favourite,
    shown_percent,
    streak_run,
)

# Odds for a round under way, or starting within SOON, are out of date if odds.db hasn't
# been updated within STALE, or has no odds for one of its games still to start.
SOON = timedelta(days=7)
STALE = timedelta(hours=24)


@dataclass(frozen=True)
class StreakGame:
    info: GameInfo  # the game as the round view shows it, with awful's tip
    sure: int  # awful's share of the engine weight, as a whole percentage
    odds: GameOdds | None  # with odds: the prices Tipping Odds used
    free_hit: bool = False  # tipped with the total at zero, so there was nothing to lose

    @property
    def winner_id(self) -> int | None:
        tip = self.info.consensus
        return tip.winner.id if tip and tip.winner else None

    @property
    def correct(self) -> bool | None:
        return self.info.consensus.correct if self.info.consensus else None


@dataclass(frozen=True)
class StreakRound:
    year: int
    name: str
    with_odds: bool  # which rule picked the games (see the module docstring)
    games: list[StreakGame]
    total: int = 0  # right in a row, after the round's latest played game (or as of now)
    played: int = 0  # of the round's games
    size: int = 0  # how many games the round has
    odds_stale: bool = False  # odds.db needs an `awful update-odds` (see odds_out_of_date)
    # With odds databases but no odds for any of the round's games, there's nothing to
    # judge the round by; odds_timing says whether `awful update-odds` could fetch some.
    odds_missing: bool = False
    odds_timing: str = "early"  # see odds_timing()


def streak(conn: sqlite3.Connection, rnd: Round) -> StreakRound:
    """The round's Streak games, by the rule that applies to this database."""
    engines = load_engines(conn)
    names = [e.name for e in engines]
    season = db.season_games(conn, rnd.year)
    games = games_needed(season, rnd.games)
    predictions = predict_games(engines, games)
    weights = consensus_weights(conn, at=round_start(rnd.games))
    teams = {t.id: t for t in db.teams(conn)}
    info = round_info(rnd, teams, predictions, names, weights)
    odds_engine = find_odds_engine(engines)
    by_round = round_weights(conn, season)
    run = streak_run(
        games,
        lambda g: consensus(g.hteam_id or 0, predictions.get(g.id, {}), by_round[g.round]),
        odds_engine,
    )
    picked = []
    priced = 0  # games with betting odds
    for g in info.games:
        if g.consensus is None or g.consensus.winner is None:
            continue
        sure = shown_percent(g.consensus_support)
        o = odds_engine.odds_for(Matchup.from_game(g.game)) if odds_engine else None
        if o is not None and not (o.home_price and o.away_price):
            o = None
        priced += o is not None
        free = g.game.id in run.free_hits
        if free or is_safe(sure, short_favourite(odds_engine, g.game), odds_engine is not None):
            picked.append(StreakGame(g, sure, o, free))
    return StreakRound(
        info.year,
        info.name,
        odds_engine is not None,
        picked,
        total=run.as_of(rnd.games),
        played=info.played,
        size=info.total,
        odds_stale=odds_out_of_date(conn, rnd),
        odds_missing=odds_engine is not None and priced == 0,
        odds_timing=odds_timing(rnd),
    )


def odds_timing(rnd: Round, now: datetime | None = None) -> str:
    """When `awful update-odds` can fetch odds for the round.

    "past": every game has started, so no more odds can be fetched. "due": the round is
    under way, or starts within SOON, so bookmakers should have odds up. "early": it's
    further off than that; odds usually appear in the week before a round.
    """
    now = now or datetime.now(UTC)
    to_start = [g for g in rnd.games if g.start > now and g.hteam_id and g.ateam_id]
    if not to_start:
        return "past"
    started = any(g.start <= now for g in rnd.games)
    if started or min(g.start for g in to_start) - now <= SOON:
        return "due"
    return "early"


def odds_out_of_date(conn: sqlite3.Connection, rnd: Round, now: datetime | None = None) -> bool:
    """Whether to suggest `awful update-odds` for this round.

    Only when there's an odds.db (The Odds API's snapshots), the round still has games to
    start, and it's under way or starts within SOON; then if odds.db's last update is older
    than STALE, or any game still to start has no odds in it.
    """
    now = now or datetime.now(UTC)
    game_db = database_file(conn)
    path = odds.odds_db_path(game_db) if game_db else None
    if path is None or not path.exists():
        return False
    if odds_timing(rnd, now) != "due":
        return False  # every game has started, or the round is too far off to worry about
    to_start = [g for g in rnd.games if g.start > now and g.hteam_id and g.ateam_id]
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as o:
            last = o.execute("SELECT value FROM meta WHERE key = 'last_live'").fetchone()
            ids = {
                row[0] for row in o.execute("SELECT DISTINCT game_id FROM odds WHERE kind = 'live'")
            }
    except sqlite3.Error:
        return True
    if last is None or datetime.fromisoformat(last[0]) < now - STALE:
        return True
    return any(g.id not in ids for g in to_start)
