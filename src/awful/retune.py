# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Search for the consensus weights that tip best (SPEC R37).

Every engine's tip is independent of the weights, so the engines are run once over every
stored game and their tips kept as arrays. Scoring a candidate set of weights is then a
few matrix products, and thousands can be tried in a moment. The score is, in order:
the number of correct tips (draws count as correct), then the smaller mean margin error.
When searching, recent seasons count more: each game counts half as much as one played
HALF_LIFE seasons later, so weights follow how the game is played now.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from awful.engines import Engine, Prediction, load_engines
from awful.engines.base import CLOSE_MARGIN, HOME_ADJUSTMENT, MARGIN_SCALE, Matchup
from awful.evaluation import scored_games
from awful.squiggle import Game

# Weights are whole percentages that total this much.
TOTAL = 100
# Points moved between two engines per hill-climbing step, coarse to fine.
STEPS = (5, 2, 1)
# Margin errors (and recency-weighted correct tips) closer than this are the same score.
EPSILON = 1e-9
# While searching, a season counts half as much as one this many seasons more recent.
# Walk-forward over 2019-2026 tipped 1,103 of 1,575 games with it, against 1,099 with
# every season counting the same (not significant; margin error 26.0 either way).
HALF_LIFE = 3.0


@dataclass(frozen=True)
class Cache:
    """Every engine's tip on every game, as arrays (G games by N engines)."""

    names: list[str]
    years: np.ndarray  # (G,) season of each game
    home_votes: np.ndarray  # 1.0 where the engine tipped the home team
    away_votes: np.ndarray  # 1.0 where it tipped the away team
    home_margin_sum: np.ndarray  # the engine's margin where it tipped home (else 0)
    away_margin_sum: np.ndarray  # the same where it tipped away
    home_margin_seen: np.ndarray  # 1.0 where it tipped home with a margin
    away_margin_seen: np.ndarray  # 1.0 where it tipped away with a margin
    outcome: np.ndarray  # (G,) +1 home won, -1 away won, 0 draw
    actual: np.ndarray  # (G,) home score minus away score

    @property
    def games(self) -> int:
        return len(self.years)

    def subset(self, mask: np.ndarray) -> Cache:
        """The games where `mask` is true."""
        return Cache(
            names=self.names,
            years=self.years[mask],
            home_votes=self.home_votes[mask],
            away_votes=self.away_votes[mask],
            home_margin_sum=self.home_margin_sum[mask],
            away_margin_sum=self.away_margin_sum[mask],
            home_margin_seen=self.home_margin_seen[mask],
            away_margin_seen=self.away_margin_seen[mask],
            outcome=self.outcome[mask],
            actual=self.actual[mask],
        )


@dataclass(frozen=True)
class Result:
    """How a set of weights did over a set of games."""

    weights: dict[str, float]
    tipped: int
    correct: int
    margin_error: float | None  # mean absolute error of the consensus margin, in points

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.tipped if self.tipped else None


@dataclass(frozen=True)
class Check:
    """One row of the held-out comparison: every season scored with weights that never
    saw it (or, for the fixed weights, with the same weights each time)."""

    label: str
    tipped: int
    correct: int
    margin_error: float | None


@dataclass(frozen=True)
class Outcome:
    """Everything `awful retune` reports."""

    games: int
    years: list[int]
    current: Result
    best: Result
    checks: list[Check]  # held-out: retuned, current, equal; empty if there is one season
    seed: int  # seeds the random starting points
    # Walk-forward (SPEC R39): retuned, current and equal weights, each scoring
    # seasons after the first two; empty with fewer than three seasons.
    walk_forward: list[Check] = field(default_factory=list)
    walk_forward_years: list[int] = field(default_factory=list)


# --- building the cache --------------------------------------------------------


def build_cache(
    names: Sequence[str],
    games: Sequence[Game],
    predictions: Sequence[Mapping[str, Prediction]],
) -> Cache:
    """Arrays from each game's engine tips (`predictions[i]` is for `games[i]`)."""
    g, n = len(games), len(names)
    shape = (g, n)
    home_votes, away_votes = np.zeros(shape), np.zeros(shape)
    home_sum, away_sum = np.zeros(shape), np.zeros(shape)
    home_seen, away_seen = np.zeros(shape), np.zeros(shape)
    outcome, actual = np.zeros(g), np.zeros(g)
    for row, (game, tips) in enumerate(zip(games, predictions, strict=True)):
        outcome[row] = 0 if game.is_draw else (1 if game.winner_id == game.hteam_id else -1)
        actual[row] = game.hscore - game.ascore
        for col, name in enumerate(names):
            tip = tips.get(name)
            if tip is None:
                continue
            home = tip.winner_id == game.hteam_id
            (home_votes if home else away_votes)[row, col] = 1.0
            if tip.margin is not None:
                (home_sum if home else away_sum)[row, col] = tip.margin
                (home_seen if home else away_seen)[row, col] = 1.0
    return Cache(
        names=list(names),
        years=np.array([game.year for game in games]),
        home_votes=home_votes,
        away_votes=away_votes,
        home_margin_sum=home_sum,
        away_margin_sum=away_sum,
        home_margin_seen=home_seen,
        away_margin_seen=away_seen,
        outcome=outcome,
        actual=actual,
    )


def collect(
    conn: sqlite3.Connection,
    engines: list[Engine] | None = None,
    on_season: Callable[[int], None] | None = None,
) -> Cache:
    """Run every engine over every stored completed home-and-away game, once."""
    engines = engines if engines is not None else load_engines(conn)
    games = scored_games(conn)
    predictions: list[dict[str, Prediction]] = []
    season = None
    for game in games:
        if game.year != season:
            season = game.year
            if on_season:
                on_season(season)
        matchup = Matchup.from_game(game)
        tips = ((engine.name, engine.predict(matchup)) for engine in engines)
        predictions.append({name: tip for name, tip in tips if tip is not None})
    return build_cache([e.name for e in engines], games, predictions)


# --- scoring -------------------------------------------------------------------


def recency(years: np.ndarray) -> np.ndarray:
    """Each game's weight while searching: 1 for the newest season in `years`, halving
    for every HALF_LIFE seasons before it."""
    if not len(years):
        return np.ones(0)
    return 0.5 ** ((years.max() - years) / HALF_LIFE)


def _vote(cache: Cache, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For (N, M) weights: whether the home team wins the weighted vote, and the sum of
    the engines' weighted margins from the home team's side, each (games, M)."""
    home_vote = np.round(cache.home_votes @ w, 9)
    away_vote = np.round(cache.away_votes @ w, 9)

    # Ties: the side whose backers' weighted average margin is bigger, else the home team.
    home_weight = cache.home_margin_seen @ w
    away_weight = cache.away_margin_seen @ w
    home_avg = np.divide(
        cache.home_margin_sum @ w, home_weight, out=np.zeros_like(home_vote), where=home_weight > 0
    )
    away_avg = np.divide(
        cache.away_margin_sum @ w, away_weight, out=np.zeros_like(away_vote), where=away_weight > 0
    )
    home = np.where(
        home_vote > away_vote, True, np.where(home_vote < away_vote, False, home_avg >= away_avg)
    )
    return home, (cache.home_margin_sum - cache.away_margin_sum) @ w


def score_many(
    cache: Cache, weights: np.ndarray, game_weight: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray, int]:
    """Score M candidate weight sets (an (M, N) array) over every game at once.

    Returns (correct tips per candidate, mean margin error per candidate, games tipped).
    With `game_weight` (one per game), correct tips and the margin error are weighted
    sums and averages, so the correct tips are no longer whole numbers.
    This reproduces `engines.consensus` and `evaluation.evaluate` exactly: a weighted
    vote, ties going to the side whose backers predict the bigger margin and then to the
    home team, equal votes for a game only weightless engines tipped, and the hybrid
    consensus margin.
    """
    w = weights.T  # (N, M)
    home, signed = _vote(cache, w)
    total = np.broadcast_to(weights.sum(axis=1)[None, :], signed.shape)
    seen = cache.home_votes + cache.away_votes  # (G, N): the engines that tipped
    weightless = seen @ w <= 0
    if weightless.any():
        equal_home, equal_signed = _vote(cache, np.ones((w.shape[0], 1)))
        home = np.where(weightless, equal_home, home)
        signed = np.where(weightless, equal_signed, signed)
        total = np.where(weightless, np.maximum(seen.sum(axis=1, keepdims=True), 1), total)
    # A side nobody backed can't win (only matters when every backer has no weight).
    home_backers = cache.home_votes.sum(axis=1, keepdims=True) > 0
    away_backers = cache.away_votes.sum(axis=1, keepdims=True) > 0
    home = np.where(~away_backers, True, np.where(~home_backers, False, home))
    tipped = home_backers | away_backers  # (G, 1)

    outcome = cache.outcome[:, None]
    right = (outcome == 0) | (home & (outcome == 1)) | (~home & (outcome == -1))
    gw = np.ones((cache.games, 1)) if game_weight is None else game_weight[:, None]
    correct = ((right & tipped) * gw).sum(axis=0)
    if game_weight is None:
        correct = correct.round().astype(int)

    # The consensus margin: the weighted average of every engine's margin from the home
    # team's side, scaled and adjusted, which never changes the tip (engines.base).
    home_margin = HOME_ADJUSTMENT + MARGIN_SCALE * signed / total
    winner_margin = np.maximum(CLOSE_MARGIN, np.where(home, home_margin, -home_margin))
    actual = np.where(home, cache.actual[:, None], -cache.actual[:, None])
    has_margin = tipped & (
        (
            cache.home_margin_seen.sum(axis=1, keepdims=True)
            + cache.away_margin_seen.sum(axis=1, keepdims=True)
        )
        > 0
    )
    error = (np.where(has_margin, np.abs(winner_margin - actual), 0.0) * gw).sum(axis=0)
    count = float((has_margin * gw).sum())
    mean_error = error / count if count else np.full(len(weights), np.nan)
    return correct, mean_error, int(tipped.sum())


def score(cache: Cache, weights: Mapping[str, float]) -> Result:
    """How one set of weights did over `cache`."""
    vector = np.array([[weights.get(name, 0.0) for name in cache.names]], dtype=float)
    correct, error, tipped = score_many(cache, vector)
    margin = None if np.isnan(error[0]) else float(error[0])
    return Result({n: weights.get(n, 0.0) for n in cache.names}, tipped, int(correct[0]), margin)


def _better(correct: float, error: float, than_correct: float, than_error: float) -> bool:
    """More correct tips wins; the same number is decided by the smaller margin error."""
    if abs(correct - than_correct) > EPSILON:
        return correct > than_correct
    return error < than_error - EPSILON


# --- searching -----------------------------------------------------------------


def to_percentages(weights: Sequence[float] | np.ndarray, floor: int) -> np.ndarray:
    """Whole-percent weights totalling 100, each at least `floor`, close to `weights`."""
    n = len(weights)
    if floor < 1:
        raise ValueError("every engine needs at least 1%")
    if floor * n > TOTAL:
        raise ValueError(f"{n} engines can't each have {floor}% of {TOTAL}%")
    raw = np.maximum(np.asarray(weights, dtype=float), 0.0)
    spare = TOTAL - floor * n
    share = raw / raw.sum() if raw.sum() > 0 else np.full(n, 1 / n)
    exact = share * spare
    whole = np.floor(exact).astype(int)
    for index in np.argsort(-(exact - whole), kind="stable")[: spare - int(whole.sum())]:
        whole[index] += 1
    return whole + floor


def _neighbours(weights: np.ndarray, step: int, floor: int) -> np.ndarray:
    """Every weight set one `step` away: `step` points moved from one engine to another."""
    moves = []
    for donor in range(len(weights)):
        if weights[donor] - step < floor:
            continue
        for taker in range(len(weights)):
            if taker != donor:
                moved = weights.copy()
                moved[donor] -= step
                moved[taker] += step
                moves.append(moved)
    return np.array(moves) if moves else np.empty((0, len(weights)), dtype=int)


def _climb(
    cache: Cache, start: np.ndarray, floor: int, game_weight: np.ndarray
) -> tuple[np.ndarray, float, float]:
    """Hill-climb from `start`: take the best single move until none improves, with
    coarse steps first. Returns the weights, their (recency-weighted) correct tips and
    margin error."""
    best = start.copy()
    correct, error, _ = score_many(cache, best[None, :].astype(float), game_weight)
    best_correct, best_error = float(correct[0]), float(error[0])
    for step in STEPS:
        while True:
            candidates = _neighbours(best, step, floor)
            if not len(candidates):
                break
            correct, error, _ = score_many(cache, candidates.astype(float), game_weight)
            top = np.flatnonzero(correct >= correct.max() - EPSILON)
            pick = top[np.argmin(error[top])]
            if not _better(float(correct[pick]), float(error[pick]), best_correct, best_error):
                break
            best, best_correct, best_error = (
                candidates[pick],
                float(correct[pick]),
                float(error[pick]),
            )
    return best, best_correct, best_error


def search(
    cache: Cache,
    starts: Sequence[Sequence[float]],
    *,
    floor: int,
    restarts: int,
    seed: int,
) -> Result:
    """The best weights found by climbing from each of `starts` and from `restarts` random
    weight sets (generated from `seed`, so the same inputs give the same answer).

    Recent seasons count more while searching (see `recency`); the returned Result
    counts every game the same."""
    game_weight = recency(cache.years)
    rng = np.random.default_rng(seed)
    n = len(cache.names)
    spare = TOTAL - floor * n
    candidates = [to_percentages(start, floor) for start in starts]
    for _ in range(restarts):
        candidates.append(to_percentages(rng.dirichlet(np.ones(n)) * max(spare, 1), floor))
    best: tuple[np.ndarray, float, float] | None = None
    for start in candidates:
        found = _climb(cache, start, floor, game_weight)
        if best is None or _better(found[1], found[2], best[1], best[2]):
            best = found
    assert best is not None, "give search at least one starting point"
    weights = {name: int(w) for name, w in zip(cache.names, best[0], strict=True)}
    return score(cache, weights)


# --- the whole job -------------------------------------------------------------


def retune(
    cache: Cache,
    current: Mapping[str, float],
    *,
    floor: int = 3,
    restarts: int = 20,
    seed: int = 0,
    on_step: Callable[[str], None] | None = None,
) -> Outcome:
    """Find the best weights for `cache`'s games and check them on held-out seasons."""
    say = on_step or (lambda _text: None)
    names = cache.names
    now = [current.get(name, 0.0) for name in names]
    equal = [1.0] * len(names)
    say("Searching for the best weights")
    best = search(cache, [now, equal], floor=floor, restarts=restarts, seed=seed)
    outcome = Outcome(
        games=cache.games,
        years=sorted({int(y) for y in cache.years}),
        current=score(cache, {n: current.get(n, 0.0) for n in names}),
        best=best,
        checks=[],
        seed=seed,
    )
    if len(outcome.years) < 2:
        return outcome

    # Leave one season out: tune on the others, then score the one the weights never saw.
    folds = {
        "Retuned": [0, 0, 0.0, 0],
        "Current weights": [0, 0, 0.0, 0],
        "Equal weights": [0, 0, 0.0, 0],
    }
    equal_weights = to_percentages(equal, floor)
    for year in outcome.years:
        say(f"Checking on {year}")
        held_out = cache.years == year
        train, test = cache.subset(~held_out), cache.subset(held_out)
        # Not from the current weights: they may have been tuned on the season held out.
        tuned = search(train, [equal], floor=floor, restarts=restarts, seed=seed + year)
        trials = {
            "Retuned": tuned.weights,
            "Current weights": {n: current.get(n, 0.0) for n in names},
            "Equal weights": dict(zip(names, (int(w) for w in equal_weights), strict=True)),
        }
        for label, weights in trials.items():
            result = score(test, weights)
            row = folds[label]
            row[0] += result.tipped
            row[1] += result.correct
            if result.margin_error is not None:
                row[2] += result.margin_error * result.tipped
                row[3] += result.tipped
    checks = [
        Check(label, row[0], row[1], row[2] / row[3] if row[3] else None)
        for label, row in folds.items()
    ]

    # Walk forward: each season scored with weights tuned on earlier seasons only.
    from awful import walkforward

    tuned = walkforward.tune_by_season(
        cache, floor=floor, restarts=restarts, seed=seed, on_step=on_step
    )
    forward = walkforward.check(cache, current, tuned, floor=floor) if tuned else []
    return Outcome(
        outcome.games,
        outcome.years,
        outcome.current,
        outcome.best,
        checks,
        seed,
        walk_forward=forward,
        walk_forward_years=sorted(tuned),
    )
