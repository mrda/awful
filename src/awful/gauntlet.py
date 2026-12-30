# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Gauntlet: one team to win each round, each team once only (SPEC R56).

awful plans every remaining round at once. A game's chance comes from the Scoring Shots
ratings as they stood when the round began, so a pick can't change once its round is
under way; with betting odds, the round being picked uses the bookmakers' chances (past
seasons' closing prices, once imported, so importing them picks played rounds again). The
plan matches teams to rounds so as to survive the most rounds, and is made afresh each
round. The web page's planGauntlet() and gauntletRun() do the same.

Replayed over 2017-2026 (182 overlapping runs, one from each possible starting round),
this survived 5.5 rounds on average (6.2 with odds), against 4.8 (5.9) for always taking
the safest team left.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace

from awful import db
from awful.engines import Engine, Matchup, load_engines
from awful.engines.scoring_shots import ScoringShotsEngine
from awful.engines.tipping_odds import find_odds_engine, home_probability
from awful.squiggle import Game

# How fast a team's chance of winning grows with its rated margin: 1 / (1 + e^(-SLOPE x
# margin)). Fitted over 2017-2026; it held for games up to a whole season ahead.
SLOPE = 0.05
# Rounds are weighted by how likely the run is to still be alive then, which depends on
# the plan itself, so the plan is refined this many times (it settles in two or three).
REFINEMENTS = 6
NEVER = 1e-6  # stands in for no chance: a team with no game that round


@dataclass(frozen=True)
class Fixture:
    game: Game
    edge: float  # what the ground is worth to the home team, in points
    chance: float | None  # the home team's, from betting odds; None without them


@dataclass(frozen=True)
class GauntletRound:
    number: int
    name: str
    fixtures: list[Fixture]
    ratings: Mapping[int, float]  # each team's, as the round began (or as of now)

    def is_over(self, following: GauntletRound | None) -> bool:
        """Whether every game is played, but for any put off until the next round or later."""
        bounce = min(f.game.start for f in following.fixtures) if following else None
        return all(
            f.game.is_complete or (bounce is not None and f.game.start >= bounce)
            for f in self.fixtures
        )

    def fixture(self, team_id: int | None) -> Fixture | None:
        """The team's game this round; None if it has a bye."""
        return next(
            (f for f in self.fixtures if team_id in (f.game.hteam_id, f.game.ateam_id)), None
        )


@dataclass(frozen=True)
class Season:
    year: int
    rounds: list[GauntletRound]
    team_ids: list[int]
    start: int  # index of the Gauntlet's first round: the last with a round for every team
    current: int  # index of the first round still to finish (the last, once all have)
    with_odds: bool


@dataclass(frozen=True)
class Pick:
    index: int  # of the round, in Season.rounds
    team_id: int | None  # None if no team that's left plays this round
    chance: float  # as judged when it was picked, 0-1
    planned: bool  # tentative: a round after the one being picked
    correct: bool | None = None  # None until the game is played; a draw isn't a win


def season(
    conn: sqlite3.Connection, year: int, engines: list[Engine] | None = None
) -> Season | None:
    """A season's home-and-away rounds, as the Gauntlet needs them; None without any."""
    engines = load_engines(conn) if engines is None else engines
    shots = next((e for e in engines if isinstance(e, ScoringShotsEngine)), None)
    rater = shots or ScoringShotsEngine(conn)
    odds_engine = find_odds_engine(engines)
    by_round: dict[int, list[Game]] = {}
    for g in db.season_games(conn, year):
        if not g.is_final and g.hteam_id is not None and g.ateam_id is not None:
            by_round.setdefault(g.round, []).append(g)
    if not by_round:
        return None
    rounds = []
    for number, games in sorted(by_round.items()):
        first = min(games, key=lambda g: (g.start, g.id))
        fixtures = []
        for g in games:
            # Judged at the round's first bounce, so nothing changes part way through it. Only
            # imported closing prices are later than that: they stand in where no live odds were.
            matchup = replace(Matchup.from_game(g), start=first.start)
            o = odds_engine.odds_for(matchup) if odds_engine else None
            chance = home_probability(o) if o else None
            edge = rater.advantage(matchup.home_id, matchup.away_id, g.venue)
            fixtures.append(Fixture(g, edge, None if chance is None else round(chance, 4)))
        ratings = rater.ratings(Matchup.from_game(first))
        rounds.append(
            GauntletRound(
                number, first.roundname, fixtures, {t: round(r, 3) for t, r in ratings.items()}
            )
        )
    team_ids = sorted(
        {t for r in rounds for f in r.fixtures for t in (f.game.hteam_id, f.game.ateam_id) if t}
    )
    begun = [i for i, r in enumerate(rounds) if any(f.game.is_complete for f in r.fixtures)]
    latest = begun[-1] if begun else 0
    following = rounds[latest + 1] if latest + 1 < len(rounds) else None
    if begun and following and rounds[latest].is_over(following):
        current = latest + 1
    else:
        current = latest
    start = max(0, len(rounds) - len(team_ids))
    return Season(year, rounds, team_ids, start, current, odds_engine is not None)


def chances(season: Season, index: int, as_of: int) -> dict[int, float]:
    """Each team's chance of winning in round `index`, as judged when `as_of` began."""
    ratings = season.rounds[as_of].ratings
    result = {}
    for f in season.rounds[index].fixtures:
        home, away = f.game.hteam_id or 0, f.game.ateam_id or 0
        if index == as_of and f.chance is not None:
            p = f.chance
        else:
            margin = ratings.get(home, 0.0) - ratings.get(away, 0.0) + f.edge
            p = 1 / (1 + math.exp(-SLOPE * margin))
        result[home], result[away] = p, 1 - p
    return result


def plan(season: Season, as_of: int, start: int, used: Collection[int] = ()) -> list[Pick]:
    """A team for each round from `start` on, leaving out those `used`, as judged at `as_of`.

    With fewer teams than rounds left, the plan covers as many rounds as there are teams.
    """
    teams = [t for t in season.team_ids if t not in used]
    indexes = range(start, len(season.rounds))[: len(teams)]
    if not indexes:
        return []
    odds = [chances(season, i, as_of) for i in indexes]
    cost = [[-math.log(max(p.get(t, 0.0), NEVER)) for t in teams] for p in odds]
    weights = [1.0] * len(cost)
    chosen: list[int] = []
    for _ in range(REFINEMENTS):
        chosen = assign([[w * c for c in row] for w, row in zip(weights, cost, strict=True)])
        # Rounds survived is the sum of the chances of being alive after each one, so a
        # round matters by how much of that sum still lies at or beyond it.
        alive, survival = 1.0, []
        for row, column in zip(cost, chosen, strict=True):
            alive *= math.exp(-row[column])
            survival.append(alive)
        ahead = [math.fsum(survival[i:]) for i in range(len(survival))]
        refined = [max(a / ahead[0], 1e-4) for a in ahead]
        if refined == weights:
            break
        weights = refined
    return [
        Pick(i, teams[column] if teams[column] in p else None, p.get(teams[column], 0.0), i > start)
        for i, column, p in zip(indexes, chosen, odds, strict=True)
    ]


def run(season: Season, view: int) -> list[Pick]:
    """awful's Gauntlet as round `view` shows it: a pick for every round.

    Rounds before it have the picks awful made as each began; later ones, and any still
    to come, are planned. awful keeps picking after a wrong one, as the reader may not
    have made the same picks.
    """
    now = min(view, season.current)
    picks: list[Pick] = []
    for index in range(season.start, now + 1):
        used = {p.team_id for p in picks if p.team_id is not None}
        planned = plan(season, index, index, used)
        if index == now:
            picks += planned
        elif planned:
            picks.append(planned[0])
        else:
            picks.append(Pick(index, None, 0.0, False))
    if now < season.start:
        picks = [replace(p, planned=True) for p in plan(season, now, season.start)]
    return [_marked(season, p, view) for p in picks]


def _marked(season: Season, pick: Pick, view: int) -> Pick:
    """The pick with its result, if its round isn't after the one being viewed."""
    fixture = season.rounds[pick.index].fixture(pick.team_id)
    if pick.index > view or fixture is None or not fixture.game.is_complete:
        return pick
    return replace(pick, correct=fixture.game.winner_id == pick.team_id)


def survived(picks: Sequence[Pick]) -> tuple[int, Pick | None]:
    """How many rounds were survived, and the pick that ended the run (None if alive)."""
    count = 0
    for p in picks:
        if p.correct is False:
            return count, p
        count += bool(p.correct)
    return count, None


def assign(cost: Sequence[Sequence[float]]) -> list[int]:
    """The column for each row that gives the least total cost, no column used twice.

    The Hungarian algorithm; there must be at least as many columns as rows.
    """
    rows, columns = len(cost), len(cost[0])
    u, v = [0.0] * (rows + 1), [0.0] * (columns + 1)
    row_of = [0] * (columns + 1)  # the row (from 1) that each column (from 1) goes to
    for row in range(1, rows + 1):
        row_of[0] = row
        column = 0
        least = [math.inf] * (columns + 1)
        previous = [0] * (columns + 1)
        seen = [False] * (columns + 1)
        while row_of[column]:
            seen[column] = True
            current, delta, following = row_of[column], math.inf, 0
            for j in range(1, columns + 1):
                if seen[j]:
                    continue
                reduced = cost[current - 1][j - 1] - u[current] - v[j]
                if reduced < least[j]:
                    least[j], previous[j] = reduced, column
                if least[j] < delta:
                    delta, following = least[j], j
            for j in range(columns + 1):
                if seen[j]:
                    u[row_of[j]] += delta
                    v[j] -= delta
                else:
                    least[j] -= delta
            column = following
        while column:
            row_of[column] = row_of[previous[column]]
            column = previous[column]
    result = [0] * rows
    for j in range(1, columns + 1):
        if row_of[j]:
            result[row_of[j] - 1] = j - 1
    return result
