# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Where awful's data comes from (SPEC R43).

Squiggle is the default. API-Sports is a backup: a different provider with the same
fixtures and results, mapped onto Squiggle's team ids, ground names and round numbers so
the rest of awful can't tell the difference.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from awful.squiggle import Game, Team


class SourceError(Exception):
    """A data source could not be reached or returned something unusable."""


class SeasonUnavailable(SourceError):
    """The source can't provide this season (e.g. it isn't covered by the account's plan).
    Sync skips such seasons and reports them, rather than stopping."""


class DataSource(Protocol):
    name: str

    def teams(self) -> list[Team]: ...

    def games(self, year: int) -> list[Game]: ...

    def close(self) -> None: ...
