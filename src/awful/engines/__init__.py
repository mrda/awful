# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Prediction engines. Importing this package registers every built-in engine."""

# Built-in engines register themselves on import, in display order.
from awful.engines import ladder as _ladder  # noqa: F401  (isort: skip)
from awful.engines import home_ground as _home_ground  # noqa: F401  (isort: skip)
from awful.engines import streak as _streak  # noqa: F401  (isort: skip)
from awful.engines import head_to_head as _head_to_head  # noqa: F401  (isort: skip)
from awful.engines import brk as _break  # noqa: F401  (isort: skip)
from awful.engines import travel as _travel  # noqa: F401  (isort: skip)
from awful.engines import elo as _elo  # noqa: F401  (isort: skip)
from awful.engines import margin_rating as _margin_rating  # noqa: F401  (isort: skip)
from awful.engines import form as _form  # noqa: F401  (isort: skip)
from awful.engines import percentage as _percentage  # noqa: F401  (isort: skip)
from awful.engines import ground_advantage as _ground_advantage  # noqa: F401  (isort: skip)
from awful.engines import scoring_shots as _scoring_shots  # noqa: F401  (isort: skip)
from awful.engines import tipping_odds as _tipping_odds  # noqa: F401  (isort: skip)
from awful.engines.base import (
    CONSENSUS_EXPLANATION,
    Consensus,
    Engine,
    Matchup,
    Prediction,
    change_weights,
    consensus,
    consensus_weights,
    engine_classes,
    find_engine,
    load_engines,
    predict_games,
    register,
    round_start,
)

__all__ = [
    "CONSENSUS_EXPLANATION",
    "Consensus",
    "Engine",
    "Matchup",
    "Prediction",
    "change_weights",
    "consensus",
    "consensus_weights",
    "engine_classes",
    "find_engine",
    "load_engines",
    "predict_games",
    "register",
    "round_start",
]
