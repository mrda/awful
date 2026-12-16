# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""What playing at a ground is worth, learned from the stored results (SPEC R41).

Nothing here is a fixed table: every estimate is fitted from the results stored when it
is asked for, using only games from before the round being tipped, so the figures move
as new seasons are added and replaying history never sees the future.

For each fit, margins in the window are explained by weighted least squares:

    margin = strength(home, season) − strength(away, season)
           + league edge × (home at home − away at home)
           + extra(home, ground) × home at home − extra(away, ground) × away at home
           + travel edge × (away travels − home travels)

"At home" means the ground is one of the club's home grounds: one where it has been the
listed home team at least MIN_HOME_GAMES times in the window. Each club's extra edge is
pulled towards 0 (so its total edge towards the league's) with the weight of
CLUB_PRIOR_GAMES games; the league and travel edges are pulled towards a starting value
with the weight of EDGE_PRIOR_GAMES games, which only matters before there is much data.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from awful import db
from awful.venues import HOME_GROUNDS, canonical, travels

# Seasons in the window (the game's own season and the ones before it).
WINDOW = 6
# A season counts half as much as one this many seasons more recent.
HALF_LIFE = 3.0
# Listed home games at a ground, in the window, for it to be one of a club's home grounds.
MIN_HOME_GAMES = 5
# How many games' worth of evidence pulls a club's extra edge towards 0.
CLUB_PRIOR_GAMES = 30.0
# Starting values for the league and travel edges, in points, and how firmly they hold.
LEAGUE_START = 6.0
TRAVEL_START = 6.0
EDGE_PRIOR_GAMES = 2.0
# A light pull on team strengths towards 0, so every season's strengths are defined.
STRENGTH_PRIOR_GAMES = 1.0


@dataclass(frozen=True)
class Fit:
    """Ground advantage as measured from games before `cutoff` (unix time)."""

    year: int
    cutoff: int
    seasons: list[int]  # the window's seasons that had games, oldest first
    league: float  # points for playing at one of your home grounds
    travel: float  # points for playing in your home region against a travelling team
    extra: dict[tuple[int, str], float] = field(default_factory=dict)  # (team, ground)
    home_games: dict[tuple[int, str], int] = field(default_factory=dict)  # games behind it
    names: dict[int, str] = field(default_factory=dict)  # team id -> name

    @property
    def key(self) -> tuple[int, int]:
        return (self.year, self.cutoff)

    def is_home(self, team_id: int, venue: str) -> bool:
        return (team_id, canonical(venue)) in self.extra

    def edge(self, team_id: int, venue: str) -> float:
        """Points `team_id` gains at `venue`: 0 unless it's one of its home grounds."""
        extra = self.extra.get((team_id, canonical(venue)))
        return 0.0 if extra is None else self.league + extra

    def travel_term(self, home_id: int, away_id: int, venue: str) -> float:
        """+1 if only the away team travels, −1 if only the home team does, else 0."""
        home, away = self.names.get(home_id, ""), self.names.get(away_id, "")
        return float(travels(away, venue)) - float(travels(home, venue))

    def ground(self, home_id: int, away_id: int, venue: str) -> float:
        """Points the ground (not travel) is worth to the listed home team."""
        return self.edge(home_id, venue) - self.edge(away_id, venue)

    def advantage(self, home_id: int, away_id: int, venue: str) -> float:
        """Points the ground and travel are worth to the listed home team (may be < 0)."""
        travel = self.travel * self.travel_term(home_id, away_id, venue)
        return self.ground(home_id, away_id, venue) + travel

    def grounds(self, team_id: int) -> list[tuple[str, float, int]]:
        """A club's home grounds: (ground, total edge, home games), largest edge first."""
        rows = [
            (venue, self.league + extra, self.home_games.get((team, venue), 0))
            for (team, venue), extra in self.extra.items()
            if team == team_id
        ]
        return sorted(rows, key=lambda row: (-row[1], row[0]))


class GroundModel:
    """Fits ground advantage on demand, once per round, from one load of the games."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.names = {t.id: t.name for t in db.teams(conn)}
        games = db.games_where(
            conn,
            "SELECT * FROM games WHERE is_final = 0 AND hteam_id IS NOT NULL"
            " AND ateam_id IS NOT NULL ORDER BY start_unix, id",
        )
        # Every home-and-away round's first kickoff, played or not, for the cut-off.
        self._round_starts: dict[tuple[int, int], int] = {}
        for g in games:
            key, start = (g.year, g.round), int(g.start.timestamp())
            self._round_starts[key] = min(self._round_starts.get(key, start), start)
        done = [g for g in games if g.is_complete]
        self._starts = [int(g.start.timestamp()) for g in done]
        self._year = np.array([g.year for g in done], dtype=int)
        self._home = np.array([g.hteam_id for g in done], dtype=int)
        self._away = np.array([g.ateam_id for g in done], dtype=int)
        self._venue = [canonical(g.venue) for g in done]
        self._margin = np.array([g.hscore - g.ascore for g in done], dtype=float)
        self._travel = np.array(
            [
                float(travels(self.names.get(int(a), ""), v))
                - float(travels(self.names.get(int(h), ""), v))
                for h, a, v in zip(self._home, self._away, self._venue, strict=True)
            ]
        )
        self._fits: dict[tuple[int, int], Fit] = {}

    def cutoff(self, year: int, round_number: int, when: datetime) -> int:
        """Results before this moment count: the round's first kickoff, or `when` if the
        round isn't stored or `when` is earlier (finals use their own kickoff)."""
        moment = int(when.timestamp())
        return min(self._round_starts.get((year, round_number), moment), moment)

    def at(self, year: int, round_number: int, when: datetime) -> Fit:
        """The fit for a game in `year`'s round `round_number`, kicking off at `when`."""
        cutoff = self.cutoff(year, round_number, when)
        count = bisect_left(self._starts, cutoff)  # games that started before the cut-off
        key = (year, count)
        if key not in self._fits:
            self._fits[key] = self._fit(year, cutoff, count)
        return self._fits[key]

    def season_start(self, year: int) -> Fit:
        """The fit from every result before `year`'s first round (or every stored result,
        if `year` has no fixture yet)."""
        starts = [start for (y, _), start in self._round_starts.items() if y == year]
        cutoff = min(starts) if starts else (self._starts[-1] + 1 if self._starts else 0)
        count = bisect_left(self._starts, cutoff)
        key = (year, count)
        if key not in self._fits:
            self._fits[key] = self._fit(year, cutoff, count)
        return self._fits[key]

    def latest(self, when: datetime) -> Fit:
        """The fit using every stored result before `when` (for `awful grounds`)."""
        moment = int(when.timestamp())
        count = bisect_left(self._starts, moment)
        # The season of the latest result: in the off-season, the one just finished.
        year = int(self._year[count - 1]) if count else when.year
        key = (year, count)
        if key not in self._fits:
            self._fits[key] = self._fit(year, moment, count)
        return self._fits[key]

    # --- fitting ---------------------------------------------------------------

    def _fit(self, year: int, cutoff: int, count: int) -> Fit:
        rows = np.flatnonzero(self._year[:count] > year - WINDOW)
        seasons = sorted({int(y) for y in self._year[rows]})
        weight = 0.5 ** ((year - self._year[rows]) / HALF_LIFE)
        homes = self._home_grounds(rows)
        if not len(rows):
            extra = dict.fromkeys(homes, 0.0)
            return Fit(year, cutoff, seasons, LEAGUE_START, TRAVEL_START, extra, homes, self.names)

        # Columns: league edge, travel edge, team strengths per season, club extras.
        strengths = sorted(
            {(int(t), int(y)) for t, y in zip(self._home[rows], self._year[rows], strict=True)}
            | {(int(t), int(y)) for t, y in zip(self._away[rows], self._year[rows], strict=True)}
        )
        extras = sorted(homes)
        s_index = {key: 2 + i for i, key in enumerate(strengths)}
        e_index = {key: 2 + len(strengths) + i for i, key in enumerate(extras)}
        x = np.zeros((len(rows), 2 + len(strengths) + len(extras)))
        for r, g in enumerate(rows):
            h, a, y, v = int(self._home[g]), int(self._away[g]), int(self._year[g]), self._venue[g]
            x[r, s_index[(h, y)]] += 1
            x[r, s_index[(a, y)]] -= 1
            if (h, v) in homes:
                x[r, 0] += 1
                x[r, e_index[(h, v)]] += 1
            if (a, v) in homes:
                x[r, 0] -= 1
                x[r, e_index[(a, v)]] -= 1
            x[r, 1] = self._travel[g]

        prior = np.zeros(x.shape[1])
        target = np.zeros(x.shape[1])
        prior[0], target[0] = EDGE_PRIOR_GAMES, LEAGUE_START
        prior[1], target[1] = EDGE_PRIOR_GAMES, TRAVEL_START
        prior[2 : 2 + len(strengths)] = STRENGTH_PRIOR_GAMES
        prior[2 + len(strengths) :] = CLUB_PRIOR_GAMES
        xw = x * weight[:, None]
        lhs = x.T @ xw + np.diag(prior)
        rhs = xw.T @ self._margin[rows] + prior * target
        beta = np.linalg.solve(lhs, rhs)
        extra = {key: float(beta[e_index[key]]) for key in extras}
        counts = {key: homes[key] for key in extras}
        return Fit(year, cutoff, seasons, float(beta[0]), float(beta[1]), extra, counts, self.names)

    def _home_grounds(self, rows: np.ndarray) -> dict[tuple[int, str], int]:
        """(team, ground) -> listed home games in the window, for each club's home grounds.

        A club with no ground reaching MIN_HOME_GAMES falls back to its listed grounds."""
        counts: dict[tuple[int, str], int] = {}
        for g in rows:
            key = (int(self._home[g]), self._venue[g])
            counts[key] = counts.get(key, 0) + 1
        homes = {key: n for key, n in counts.items() if n >= MIN_HOME_GAMES}
        have = {team for team, _ in homes}
        for team, name in self.names.items():
            if team not in have:
                for venue in HOME_GROUNDS.get(name, ()):
                    homes[(team, venue)] = counts.get((team, venue), 0)
        return homes
