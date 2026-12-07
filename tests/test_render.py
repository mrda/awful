from datetime import UTC, datetime

from rich.console import Console

from awful.render import _time, round_view
from awful.rounds import Round
from awful.squiggle import Game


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


def render(rnd, width):
    console = Console(width=width, record=True, color_system=None)
    console.print(round_view(rnd, {1: "Adelaide", 2: "Greater Western Sydney"}, width))
    return console.export_text()


def test_time_in_venue_local_zone():
    # 10:00 UTC on 7 March is 8:30pm in Adelaide (ACDT) and 6pm in Perth (AWST).
    start = datetime(2026, 3, 7, 10, tzinfo=UTC)
    assert _time(make(start, "Adelaide Oval")).plain == "8:30pm ACDT"
    assert _time(make(start, "Perth Stadium")).plain == "6pm AWST"


def test_round_view_wide_and_narrow():
    rnd = Round(
        2026,
        1,
        "Round 1",
        [
            make(datetime(2026, 3, 7, 10, tzinfo=UTC), "Adelaide Oval", 100, 80, 100),
        ],
    )
    wide = render(rnd, 100)
    assert "Sat 7 Mar" in wide and "8:30pm ACDT" in wide
    assert "GWS Giants" in wide and "100–80" in wide and "Adelaide Oval" in wide
    narrow = render(rnd, 60)
    assert "Adelaide Oval" not in narrow and "100–80" in narrow
    assert "…" not in narrow


def test_off_season_label():
    rnd = Round(2027, 1, "Round 1", [make(datetime(2027, 3, 18, 8, tzinfo=UTC), "M.C.G.")], True)
    assert "next season" in render(rnd, 80)
