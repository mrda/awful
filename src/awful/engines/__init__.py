# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Prediction engines. Importing this package registers every built-in engine."""

from awful.engines import ladder as _ladder  # noqa: F401  (registers the Ladder engine)
from awful.engines.base import (
    Engine,
    Matchup,
    Prediction,
    engine_classes,
    load_engines,
    predict_games,
    register,
)

__all__ = [
    "Engine",
    "Matchup",
    "Prediction",
    "engine_classes",
    "load_engines",
    "predict_games",
    "register",
]
