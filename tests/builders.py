# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Build small synthetic seasons for precise tests."""

from datetime import UTC, datetime, timedelta

from awful import db
from awful.squiggle import Game, Team

TEAMS = [
    Team(i, name, name[:3].upper(), 1900, 9999)
    for i, name in enumerate(["Ants", "Bees", "Cats", "Dogs"], start=1)
]
ANTS, BEES, CATS, DOGS = (t.id for t in TEAMS)

_next_id = iter(range(1, 10**6))


def game(year, rnd, home, away, hscore=None, ascore=None, *, venue="M.C.G.", is_final=0, day=0):
    """A game; scores of None mean unplayed. `day` orders games within a round."""
    played = hscore is not None
    winner = None
    if played and hscore != ascore:
        winner = home if hscore > ascore else away
    return Game(
        id=next(_next_id),
        year=year,
        round=rnd,
        roundname=f"Round {rnd}",
        is_final=is_final,
        start=datetime(year, 3, 1, tzinfo=UTC) + timedelta(weeks=rnd, days=day),
        venue=venue,
        hteam_id=home,
        ateam_id=away,
        hscore=hscore or 0,
        ascore=ascore or 0,
        complete=100 if played else 0,
        winner_id=winner,
        updated="",
    )


def store(conn, games):
    db.upsert_teams(conn, TEAMS)
    for year in sorted({g.year for g in games}):
        db.replace_season(conn, year, [g for g in games if g.year == year])


def known[T](value: T | None) -> T:
    """`value`, which the test expects to be there (and fails if it isn't)."""
    assert value is not None
    return value
