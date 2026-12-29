# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Client for the Squiggle AFL API (https://api.squiggle.com.au/)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Self

import httpx

from awful.config import SQUIGGLE_BASE_URL, user_agent

DEFAULT_TIMEOUT = 20.0


class SquiggleError(Exception):
    """The Squiggle API could not be reached or returned something unusable."""


@dataclass(frozen=True, slots=True)
class Team:
    id: int
    name: str
    abbrev: str
    debut: int
    retirement: int

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Team:
        return cls(
            id=data["id"],
            name=data["name"],
            abbrev=data["abbrev"],
            debut=data["debut"],
            retirement=data["retirement"],
        )


# What every game must have; the rest may be null until it's known.
_REQUIRED = (
    "id",
    "year",
    "round",
    "roundname",
    "is_final",
    "unixtime",
    "venue",
    "complete",
    "updated",
)


@dataclass(frozen=True, slots=True)
class Game:
    id: int
    year: int
    round: int
    roundname: str
    is_final: int
    start: datetime  # timezone-aware, UTC
    venue: str
    hteam_id: int | None  # None for finals not yet decided
    ateam_id: int | None
    hscore: int
    ascore: int
    complete: int  # percentage complete, 0-100
    winner_id: int | None  # None if unplayed or drawn
    updated: str
    # Goals and behinds (scoring shots = goals + behinds); None before the game starts,
    # or when Squiggle didn't give them.
    hgoals: int | None = None
    hbehinds: int | None = None
    agoals: int | None = None
    abehinds: int | None = None

    @property
    def is_complete(self) -> bool:
        return self.complete == 100

    @property
    def is_draw(self) -> bool:
        return self.is_complete and self.hscore == self.ascore

    @property
    def goals_behinds(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        """((home goals, behinds), (away goals, behinds)), or None if not known."""
        hg, hb, ag, ab = self.hgoals, self.hbehinds, self.agoals, self.abehinds
        if hg is None or hb is None or ag is None or ab is None:
            return None
        return (hg, hb), (ag, ab)

    @property
    def has_shots(self) -> bool:
        """Whether both teams' goals and behinds are known."""
        return self.goals_behinds is not None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Game:
        for field in _REQUIRED:
            if data[field] is None:
                raise ValueError(f"no {field}")
        return cls(
            id=data["id"],
            year=data["year"],
            round=data["round"],
            roundname=data["roundname"],
            is_final=data["is_final"],
            start=datetime.fromtimestamp(data["unixtime"], tz=UTC),
            venue=data["venue"],
            hteam_id=data["hteamid"],
            ateam_id=data["ateamid"],
            hscore=data["hscore"] or 0,
            ascore=data["ascore"] or 0,
            complete=data["complete"],
            winner_id=data["winnerteamid"],
            updated=data["updated"],
            hgoals=data.get("hgoals"),
            hbehinds=data.get("hbehinds"),
            agoals=data.get("agoals"),
            abehinds=data.get("abehinds"),
        )


class SquiggleClient:
    """Thin wrapper over the Squiggle API. Use as a context manager."""

    def __init__(
        self,
        base_url: str = SQUIGGLE_BASE_URL,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url,
            headers={"User-Agent": user_agent()},
            timeout=timeout,
            transport=transport,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def fetch(self, query: str, **params: Any) -> dict[str, Any]:
        """Return the raw JSON response for a Squiggle query, e.g. fetch("games", year=2026)."""
        try:
            response = self._http.get("", params={"q": query, **params})
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise SquiggleError(f"Squiggle returned HTTP {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise SquiggleError(f"Could not reach Squiggle: {exc}") from exc
        except ValueError as exc:
            raise SquiggleError("Squiggle returned invalid JSON") from exc
        if not isinstance(data, dict) or query not in data:
            raise SquiggleError(f"Unexpected Squiggle response for {query!r}")
        return data

    def teams(self) -> list[Team]:
        with _complete("teams"):
            return [Team.from_api(t) for t in self.fetch("teams")["teams"]]

    def games(self, year: int) -> list[Game]:
        with _complete(f"{year} games"):
            return [Game.from_api(g) for g in self.fetch("games", year=year)["games"]]


@contextmanager
def _complete(what: str) -> Iterator[None]:
    """Report a record with something missing or malformed as a SquiggleError."""
    try:
        yield
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise SquiggleError(f"Squiggle returned incomplete {what}") from exc
