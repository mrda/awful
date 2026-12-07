# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Pluggable prediction framework (SPEC R4, R17)."""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from awful.squiggle import Game


@dataclass(frozen=True, slots=True)
class Matchup:
    """The question every engine answers: these two teams, at this ground, who wins?

    `year`, `round` and `start` say *when* the game is, so engines only use information
    available before it (important when replaying history, SPEC R9).
    """

    year: int
    round: int
    home_id: int
    away_id: int
    venue: str
    start: datetime

    @classmethod
    def from_game(cls, game: Game) -> Matchup:
        if game.hteam_id is None or game.ateam_id is None:
            raise ValueError(f"game {game.id} has no teams yet")
        return cls(game.year, game.round, game.hteam_id, game.ateam_id, game.venue, game.start)


@dataclass(frozen=True, slots=True)
class Prediction:
    """An engine's tip. Engines always pick a winner; they never tip a draw."""

    winner_id: int
    confidence: float | None = None  # probability the tip is right, 0.5-1.0
    margin: float | None = None  # predicted winning margin, in points

    def is_correct(self, game: Game) -> bool | None:
        """Whether the tip was right; draws count as correct. None if not yet played."""
        if not game.is_complete:
            return None
        return game.is_draw or game.winner_id == self.winner_id


class Engine(ABC):
    """Base class for prediction engines. Subclasses set `name` and implement `predict`.

    One instance is used per command, so engines may cache within an instance.
    """

    name: ClassVar[str]
    description: ClassVar[str]

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    @abstractmethod
    def predict(self, matchup: Matchup) -> Prediction: ...


_REGISTRY: dict[str, type[Engine]] = {}


def register(cls: type[Engine]) -> type[Engine]:
    """Class decorator adding an engine to the registry. Names must be unique (R17)."""
    name = getattr(cls, "name", "").strip()
    if not name:
        raise ValueError(f"{cls.__name__} must define a name")
    if name.casefold() in (n.casefold() for n in _REGISTRY):
        raise ValueError(f"an engine named {name!r} is already registered")
    _REGISTRY[name] = cls
    return cls


def engine_classes() -> list[type[Engine]]:
    """Registered engines, in registration order."""
    return list(_REGISTRY.values())


def load_engines(conn: sqlite3.Connection) -> list[Engine]:
    return [cls(conn) for cls in engine_classes()]


def predict_games(engines: list[Engine], games: list[Game]) -> dict[int, dict[str, Prediction]]:
    """Each engine's prediction for each game with known teams: {game id: {engine name: tip}}."""
    return {
        game.id: {engine.name: engine.predict(Matchup.from_game(game)) for engine in engines}
        for game in games
        if game.hteam_id is not None and game.ateam_id is not None
    }
