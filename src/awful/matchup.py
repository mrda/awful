# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""A team's form going into a game: the facts in the web app's team pop-up (SPEC R46).

Everything is as it stood when the game started, so a past round shows what was known
then: the team's record against its opponent and at the ground, its last few results,
its last few meetings with the opponent and its place on the ladder before the round.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import Literal

from awful.ladder import LadderEntry, ladder
from awful.queries import Record, head_to_head_games, recent_games, venue_record
from awful.squiggle import Game

# How many recent results, and recent meetings with the opponent, to show.
RECENT_GAMES = 3
# Before this round, only this season's games count as recent (a new season, a new side).
SEASON_ONLY_BEFORE_ROUND = 3


@dataclass(frozen=True, slots=True)
class Result:
    """One of the team's recent games, from the team's side."""

    game: Game
    opponent_id: int
    points_for: int
    points_against: int
    result: Literal["W", "L", "D"]
    shots_for: tuple[int, int] | None = None  # (goals, behinds), None when unknown
    shots_against: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class Form:
    team_id: int
    opponent_id: int
    against: Record  # against the opponent, every stored game before this one
    ground: Record  # at this ground, likewise
    recent: list[Result]  # newest first
    meetings: list[Result]  # the last few games against the opponent, newest first
    season_only: bool  # recent results are limited to this season
    ladder: LadderEntry | None  # before this round; None before the team's first game


def _result(game: Game, team_id: int) -> Result:
    home = game.hteam_id == team_id
    scored, conceded = (game.hscore, game.ascore) if home else (game.ascore, game.hscore)
    outcome = "W" if scored > conceded else "L" if scored < conceded else "D"
    opponent = game.ateam_id if home else game.hteam_id
    assert opponent is not None  # a played game has both teams
    shots = game.goals_behinds
    if shots is None:
        return Result(game, opponent, scored, conceded, outcome)
    ours, theirs = shots if home else (shots[1], shots[0])
    return Result(game, opponent, scored, conceded, outcome, ours, theirs)


def _record(games: list[Game], team_id: int) -> Record:
    results = [_result(g, team_id).result for g in games]
    return Record(results.count("W"), results.count("L"), results.count("D"))


def ladders(conn: sqlite3.Connection) -> Callable[[int, int], dict[int, LadderEntry]]:
    """Ladder lookups by (year, through round), each worked out once."""

    @cache
    def lookup(year: int, through_round: int) -> dict[int, LadderEntry]:
        return {e.team_id: e for e in ladder(conn, year, through_round)}

    return lookup


def form(
    conn: sqlite3.Connection,
    game: Game,
    team_id: int,
    ladder_at: Callable[[int, int], dict[int, LadderEntry]] | None = None,
) -> Form:
    """`team_id`'s form going into `game` (one of its two teams)."""
    if team_id not in (game.hteam_id, game.ateam_id) or None in (game.hteam_id, game.ateam_id):
        raise ValueError(f"team {team_id} isn't playing in game {game.id}")
    opponent = game.ateam_id if team_id == game.hteam_id else game.hteam_id
    assert opponent is not None  # checked above
    season_only = not game.is_final and game.round < SEASON_ONLY_BEFORE_ROUND
    recent = recent_games(
        conn,
        team_id,
        before=game.start,
        count=RECENT_GAMES,
        year=game.year if season_only else None,
    )
    # Finals rounds come after every home-and-away round, so this is the final ladder.
    entry = (ladder_at or ladders(conn))(game.year, game.round - 1).get(team_id)
    met = head_to_head_games(conn, team_id, opponent, before=game.start)
    return Form(
        team_id=team_id,
        opponent_id=opponent,
        against=_record(met, team_id),
        ground=venue_record(conn, team_id, game.venue, before=game.start),
        recent=[_result(g, team_id) for g in recent],
        meetings=[_result(g, team_id) for g in reversed(met[-RECENT_GAMES:])],
        season_only=season_only,
        ladder=entry if entry is not None and entry.played else None,
    )
