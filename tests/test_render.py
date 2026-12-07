# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime

from rich.console import Console

from awful.render import _time, round_view
from awful.rounds import Round
from awful.squiggle import Game, Team


def make(start, venue, hscore=0, ascore=0, complete=0):
    return Game(
        id=1,
        year=2026,
        round=1,
        roundname="Round 1",
        is_final=0,
        start=start,
        venue=venue,
        hteam_id=1,
        ateam_id=2,
        hscore=hscore,
        ascore=ascore,
        complete=complete,
        winner_id=1 if hscore > ascore else None,
        updated="",
    )


TEAMS = {
    1: Team(1, "Adelaide", "ADE", 1991, 9999),
    2: Team(2, "Greater Western Sydney", "GWS", 2012, 9999),
}


def render(rnd, width):
    console = Console(width=width, record=True, color_system=None)
    console.print(round_view(rnd, TEAMS, width))
    return console.export_text()


def played(hscore, ascore):
    return make(datetime(2026, 3, 7, 10, tzinfo=UTC), "Adelaide Oval", hscore, ascore, 100)


def test_time_in_venue_local_zone():
    # 10:00 UTC on 7 March is 8:30pm in Adelaide (ACDT) and 6pm in Perth (AWST).
    start = datetime(2026, 3, 7, 10, tzinfo=UTC)
    assert _time(make(start, "Adelaide Oval")).plain == "8:30pm ACDT"
    assert _time(make(start, "Perth Stadium")).plain == "6pm AWST"


def test_completed_round_shows_result_at_every_width():
    rnd = Round(2026, 1, "Round 1", [played(100, 80)])
    wide = render(rnd, 100)
    assert "Sat 7 Mar" in wide and "8:30pm ACDT" in wide
    assert "GWS Giants" in wide and "100–80" in wide and "ADE by 20" in wide
    assert "Adelaide Oval" in wide
    medium = render(rnd, 80)
    assert "GWS Giants" in medium and "ADE by 20" in medium and "Adelaide Oval" not in medium
    narrow = render(rnd, 50)
    assert "GWS " in narrow and "ADE by 20" in narrow and "…" not in narrow


def test_draw():
    assert "Draw" in render(Round(2026, 1, "Round 1", [played(70, 70)]), 100)


def test_upcoming_round_has_no_result_column_and_keeps_names():
    upcoming = make(datetime(2026, 3, 7, 10, tzinfo=UTC), "Adelaide Oval")
    out = render(Round(2026, 1, "Round 1", [upcoming]), 60)
    assert "GWS Giants" in out and " by " not in out and "…" not in out


def test_off_season_label():
    rnd = Round(2027, 1, "Round 1", [make(datetime(2027, 3, 18, 8, tzinfo=UTC), "M.C.G.")], True)
    assert "next season" in render(rnd, 80)
