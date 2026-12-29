# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Walk-forward evaluation (SPEC R39).

Score each season with consensus weights tuned only on the seasons before it, so the
result is what awful could really have tipped at the time. The tuning is the same search
as `awful retune` (awful.retune.search); engines already see only games before each
kickoff, so nothing here ever learns from the season it scores.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping

from awful.retune import Cache, Check, score, search, to_percentages

# Seasons used only for tuning before the first scored one (Elo and Margin Rating also
# need a season to warm up).
WARMUP = 2
# Random starting points per search, as `awful retune` uses by default.
RESTARTS = 20


def scored_years(years: Iterable[int]) -> list[int]:
    """The seasons walk-forward scores: every stored season after the first WARMUP."""
    return sorted(set(years))[WARMUP:]


def tune_by_season(
    cache: Cache,
    *,
    floor: int = 3,
    restarts: int = RESTARTS,
    seed: int = 0,
    on_step: Callable[[str], None] | None = None,
) -> dict[int, dict[str, float]]:
    """For each scored season, the best weights found on the seasons before it only.

    The search never starts from today's weights: they were tuned on later seasons."""
    say = on_step or (lambda _text: None)
    names = cache.names
    starts = [[1.0] * len(names)]
    tuned: dict[int, dict[str, float]] = {}
    for year in scored_years({int(y) for y in cache.years}):
        say(f"Tuning on seasons before {year}")
        train = cache.subset(cache.years < year)
        found = search(train, starts, floor=floor, restarts=restarts, seed=seed + year)
        tuned[year] = {name: float(w) for name, w in found.weights.items()}
    return tuned


def check(
    cache: Cache,
    current: Mapping[str, float],
    tuned: Mapping[int, Mapping[str, float]],
    *,
    floor: int = 3,
) -> list[Check]:
    """Walk-forward weights (`tuned`, from tune_by_season) against the current and equal
    weights, each scored on the same seasons."""
    names = cache.names
    equal = dict(zip(names, map(float, to_percentages([1.0] * len(names), floor)), strict=True))
    trials: dict[str, Callable[[int], Mapping[str, float]]] = {
        "Retuned": lambda year: tuned[year],
        "Current weights": lambda _year: current,
        "Equal weights": lambda _year: equal,
    }
    rows = []
    for label, weights_for in trials.items():
        tipped = correct = 0
        error_sum, error_count = 0.0, 0
        for year in sorted(tuned):
            result = score(cache.subset(cache.years == year), dict(weights_for(year)))
            tipped += result.tipped
            correct += result.correct
            if result.margin_error is not None:
                error_sum += result.margin_error * result.tipped
                error_count += result.tipped
        rows.append(Check(label, tipped, correct, error_sum / error_count if error_count else None))
    return rows
