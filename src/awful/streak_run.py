# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The season's running Streak total, and its free hits (SPEC R54).

Streak tips a season's safest games in the order they start. Each one it gets right adds
one to the total, and a wrong one sends it back to zero. With the total at zero there's
nothing to lose, so the next game is a free hit: the first to start once the lost game's
final siren has gone, tipped however unsure awful is. The web
page's streakRun() does the same with the reader's own weights.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from awful.engines import Consensus, Matchup
from awful.engines.tipping_odds import SHORT_PRICE, TippingOddsEngine
from awful.squiggle import Game

STREAK_SUPPORT = 0.9

# Squiggle stamps a game (in Melbourne time) as it finishes, but a few were stamped again
# later. A stamp this many minutes after the bounce is taken as the final siren; without
# one, a game is taken to last as long as most do.
SQUIGGLE_TIME = ZoneInfo("Australia/Melbourne")
LIKELY_MINUTES = range(110, 201)
USUAL_MINUTES = 160


@dataclass
class StreakRun:
    """A season's Streak, game by game."""

    total: int = 0  # right in a row, as things stand
    best: int = 0  # the longest run so far
    free_hits: set[int] = field(default_factory=set)  # ids of the games that were, or are
    totals: dict[int, int] = field(default_factory=dict)  # played game id -> total after it

    def as_of(self, round_games: list[Game]) -> int:
        """The total after the round's latest played game; the current one if none has been."""
        played = [g for g in round_games if g.id in self.totals]
        if not played:
            return self.total
        return self.totals[max(played, key=lambda g: (g.start, g.id)).id]


def game_minutes(game: Game) -> int:
    """How long a played game took, from the bounce to the final siren."""
    try:
        stamped = datetime.fromisoformat(game.updated).replace(tzinfo=SQUIGGLE_TIME)
    except ValueError:
        return USUAL_MINUTES
    minutes = round((stamped - game.start).total_seconds() / 60)
    return minutes if minutes in LIKELY_MINUTES else USUAL_MINUTES


def shown_percent(share: float | None) -> int:
    """A share as the round view shows it: a whole percentage, halves rounded up."""
    return math.floor((share or 0.0) * 100 + 0.5)


def _short(home_price: float, away_price: float) -> bool:
    """Whether the favourite's price, to the cent as shown, is SHORT_PRICE or shorter."""
    return round(min(home_price, away_price), 2) <= SHORT_PRICE


def short_favourite(odds_engine: TippingOddsEngine | None, game: Game) -> bool:
    """Whether the game has betting odds, with a favourite short enough for Streak."""
    if odds_engine is None or game.hteam_id is None or game.ateam_id is None:
        return False
    o = odds_engine.odds_for(Matchup.from_game(game))
    return bool(o and o.home_price and o.away_price and _short(o.home_price, o.away_price))


def is_safe(sure: int, short: bool, with_odds: bool) -> bool:
    """Whether Streak lists a game awful is `sure` percent of (see awful.streak)."""
    return (sure >= STREAK_SUPPORT * 100 and short) if with_odds else sure == 100


def games_needed(season_games: list[Game], round_games: list[Game]) -> list[Game]:
    """The home-and-away games that decide a round's total and free hits, in start order."""
    last = max(g.start for g in round_games)
    begun = any(g.is_complete for g in round_games)
    return [
        g
        for g in season_games
        if not g.is_final and (g.start <= last or (g.is_complete and not begun))
    ]


def streak_run(
    games: list[Game],
    tip: Callable[[Game], Consensus | None],
    odds_engine: TippingOddsEngine | None,
) -> StreakRun:
    """Replay a season's home-and-away `games`, in start order, with awful's tip for each."""
    run = StreakRun()
    waiting = False  # on a free hit that hasn't been played
    siren: datetime | None = None  # the final siren of the last game it got wrong
    for game in games:
        if game.is_final or game.hteam_id is None or game.ateam_id is None:
            continue
        free = run.total == 0 and not waiting and (siren is None or game.start >= siren)
        if not game.is_complete:
            if free:
                run.free_hits.add(game.id)
                waiting = True
            continue
        made = tip(game)
        if made is not None:
            sure = shown_percent(made.support if made.engines > 1 else None)
            if free:
                run.free_hits.add(game.id)
            if free or is_safe(sure, short_favourite(odds_engine, game), odds_engine is not None):
                if made.is_correct(game):
                    run.total += 1
                    run.best = max(run.best, run.total)
                else:
                    run.total = 0
                    waiting = False
                    ended = game.start + timedelta(minutes=game_minutes(game))
                    siren = max(siren, ended) if siren else ended
        run.totals[game.id] = run.total
    return run
