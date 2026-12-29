# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from dataclasses import replace
from datetime import UTC, datetime

from rich.console import Console

from awful.engines import Prediction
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


def render(rnd, width, predictions=None, engine_names=None):
    console = Console(width=width, record=True, color_system=None)
    console.print(round_view(rnd, TEAMS, console, predictions, engine_names))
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
    medium = render(rnd, 60)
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


def tips_for(game_, **by_engine):
    return {game_.id: {name.replace("_", " "): p for name, p in by_engine.items()}}


def test_game_line_shows_consensus_and_engine_lines_beneath():
    g = played(100, 80)
    rnd = Round(2026, 1, "Round 1", [g])
    preds = tips_for(
        g,
        Ladder=Prediction(1, margin=10),
        Home_Ground=Prediction(1, margin=20),
        Coin_flip=Prediction(2),
    )
    lines = render(rnd, 120, preds, ["Ladder", "Home Ground", "Coin flip"]).splitlines()
    game_line = next(line for line in lines if "100–80" in line)
    assert "Consensus" in "\n".join(lines)
    # Consensus margin: 1.87 x the average home margin (30 / 3) - 1.3 = 17.4.
    assert "ADE by 17 ✓" in game_line and "67%" in game_line
    below = lines[lines.index(game_line) + 1 : lines.index(game_line) + 4]
    assert [line.split()[0] for line in below] == ["Ladder", "Home", "Coin"]
    assert all(line.startswith("  ") for line in below)
    assert "ADE by 10 ✓" in below[0] and "ADE by 20 ✓" in below[1] and "GWS ✗" in below[2]


def test_single_engine_has_no_support_share():
    g = played(100, 80)
    out = render(Round(2026, 1, "Round 1", [g]), 100, tips_for(g, Ladder=Prediction(1)), ["Ladder"])
    assert "100%" not in out
    assert "  Ladder" in out


def test_tips_survive_narrow_terminals():
    g = played(100, 80)
    out = render(
        Round(2026, 1, "Round 1", [g]), 50, tips_for(g, Ladder=Prediction(1, margin=9)), ["Ladder"]
    )
    assert "ADE by 9 ✓" in out and "Ladder" in out and "…" not in out


def test_upcoming_tip_has_no_mark():
    upcoming = make(datetime(2026, 3, 7, 10, tzinfo=UTC), "Adelaide Oval")
    out = render(
        Round(2026, 1, "Round 1", [upcoming]),
        100,
        tips_for(upcoming, Ladder=Prediction(2)),
        ["Ladder"],
    )
    assert "GWS" in out and "✓" not in out and "✗" not in out


def test_weights_change_consensus_and_share():
    g = played(100, 80)
    preds = tips_for(g, Ladder=Prediction(1, margin=10), Home_Ground=Prediction(2, margin=8))
    rnd = Round(2026, 1, "Round 1", [g])
    console = Console(width=120, record=True, color_system=None)
    console.print(
        round_view(
            rnd, TEAMS, console, preds, ["Ladder", "Home Ground"], {"Ladder": 30, "Home Ground": 70}
        )
    )
    game_line = next(line for line in console.export_text().splitlines() if "100–80" in line)
    # 1.87 x (0.3 x 10 - 0.7 x 8) - 1.3 = -6.2, i.e. GWS by 6.
    assert "GWS by 6 ✗" in game_line and "70%" in game_line


def test_consensus_view():
    from awful.render import consensus_view

    console = Console(width=100, record=True, color_system=None)
    console.print(consensus_view({"Ladder": 70, "Home Ground": 30}, {"Ladder"}, {}))
    out = console.export_text()
    assert "Ladder" in out and "70%" in out and "custom" in out and "default" in out
    assert "⚠" not in out
    console = Console(width=100, record=True, color_system=None)
    console.print(consensus_view({"Ladder": 60, "Home Ground": 40, "New": 0}, set(), {}))
    assert "⚠" not in console.export_text()


def test_round_title_summarises_the_round():
    out = render(Round(2026, 1, "Round 1", [played(100, 80)]), 100).splitlines()[0]
    assert "2026 · Round 1" in out and "1 game · Sat 7 Mar · all played" in out


def test_round_title_counts_played_games():
    later = make(datetime(2026, 3, 8, 5, tzinfo=UTC), "Adelaide Oval")
    out = render(Round(2026, 1, "Round 1", [played(90, 80), later]), 100)
    assert "2 games · Sat 7 – Sun 8 Mar · 1 of 2 played" in out


def test_live_game_shows_score_without_mark():
    live = make(datetime(2026, 3, 7, 10, tzinfo=UTC), "Adelaide Oval", 40, 30, complete=55)
    out = render(
        Round(2026, 1, "Round 1", [live]), 100, tips_for(live, Ladder=Prediction(1)), ["Ladder"]
    )
    assert "40–30" in out and "live" in out and "✓" not in out and "Tips this round" not in out


def test_tally_counts_correct_tips():
    g = played(100, 80)
    preds = tips_for(g, Ladder=Prediction(1), Home_Ground=Prediction(2))
    out = render(Round(2026, 1, "Round 1", [g]), 120, preds, ["Ladder", "Home Ground"])
    assert "Tips this round" in out and "Ladder 1/1" in out and "Home Ground 0/1" in out


def test_tally_wraps_between_entries():
    g = played(100, 80)
    names = [f"Engine {n}" for n in range(8)]
    preds = {g.id: {name: Prediction(1) for name in names}}
    out = render(Round(2026, 1, "Round 1", [g]), 40, preds, names)
    tally = out[out.index("Tips this round") :].splitlines()
    assert len(tally) > 1
    for line in tally:
        assert not line.rstrip().endswith("Engine")  # never split "Engine n 1/1"


def test_table_view_narrows_gracefully():
    from awful.ladder import LadderEntry
    from awful.render import table_view

    entries = [LadderEntry(1, 2, "Greater Western Sydney", 3, 2, 1, 0, 300, 250)]

    def show(width):
        console = Console(width=width, record=True, color_system=None)
        console.print(table_view(2026, "after Round 3", entries, TEAMS, console))
        return console.export_text()

    wide, medium, narrow = show(100), show(40), show(32)
    assert "after Round 3" in wide and "GWS Giants" in wide and "300" in wide and "120.0" in wide
    assert "GWS Giants" in medium and "Agst" not in medium and "120.0" in medium
    assert "GWS " in narrow and "Giants" not in narrow and "8" in narrow.splitlines()[-1]


def test_tally_keeps_engine_order_when_an_engine_abstains_first():
    first, second = played(100, 80), played(90, 80)
    second = replace(second, id=2)
    preds = {
        first.id: {"Ladder": Prediction(1)},
        second.id: {"Travel": Prediction(1), "Ladder": Prediction(1)},
    }
    out = render(Round(2026, 1, "Round 1", [first, second]), 120, preds, ["Travel", "Ladder"])
    tally = out[out.index("Tips this round") :]
    assert tally.index("Travel") < tally.index("Ladder")


def test_engines_listed_by_consensus_weight():
    g = played(100, 80)
    preds = tips_for(g, Ladder=Prediction(1), Elo=Prediction(1), Break=Prediction(2))
    rnd = Round(2026, 1, "Round 1", [g])
    console = Console(width=120, record=True, color_system=None)
    weights = {"Ladder": 15.0, "Elo": 35.0, "Break": 15.0}
    console.print(round_view(rnd, TEAMS, console, preds, ["Ladder", "Break", "Elo"], weights))
    out = console.export_text()
    lines = [line.split()[0] for line in out.splitlines() if line.strip()]
    engine_lines = [w for w in lines if w in weights]
    assert engine_lines == ["Elo", "Ladder", "Break"]
    tally = out.split("Tips this round")[1]
    assert tally.index("Elo") < tally.index("Ladder") < tally.index("Break")


def test_scores_show_goals_and_behinds_with_the_dashes_lined_up():
    first = replace(played(76, 64), hgoals=12, hbehinds=4, agoals=8, abehinds=16)
    second = replace(played(102, 99), id=2, hgoals=15, hbehinds=12, agoals=16, abehinds=3)
    out = render(Round(2026, 1, "Round 1", [first, second]), 120)
    lines = [line for line in out.splitlines() if "(76)" in line or "(102)" in line]
    assert "12.4 (76)  –  8.16 (64)" in lines[0]
    assert "15.12 (102)  –  16.3 (99)" in lines[1]
    assert lines[0].index("–") == lines[1].index("–")
    # Too narrow for goals and behinds: points only.
    narrow = render(Round(2026, 1, "Round 1", [first, second]), 40)
    assert "76–64" in narrow and "12.4" not in narrow


def test_odds_notes_dont_change_how_later_games_are_drawn():
    first = replace(played(80, 60), hteam_id=2, ateam_id=1)
    rnd = Round(2026, 1, "Round 1", [first, replace(played(80, 60), id=2)])
    # The first note ends in a short price, the second in a long one.
    tips = {
        1: {"Tipping Odds": Prediction(1, 20, note="$3.40 v $1.30")},
        2: {"Tipping Odds": Prediction(1, 20, note="$1.30 v $3.40")},
    }
    wide = render(rnd, 200, tips, ["Tipping Odds"])
    assert wide.count("GWS Giants") == 2
    narrow = render(rnd, 60, tips, ["Tipping Odds"])
    assert "…" not in narrow and narrow.count("ADE ✓") == 4


def test_a_round_with_placeholder_dates_says_so():
    noon = datetime(2026, 7, 6, 2, tzinfo=UTC)  # 12pm in Melbourne
    games = [replace(make(noon, "M.C.G."), id=i) for i in (1, 2)]
    text = render(Round(2026, 1, "Round 1", games), 100)
    assert "dates to be confirmed" in text and "Date to be confirmed" in text
    assert text.count("TBC") == 2 and "12pm" not in text


def test_halves_round_up_like_the_web_page():
    g = played(80, 60)
    text = render(
        Round(2026, 1, "Round 1", [g]), 120, tips_for(g, A=Prediction(1, margin=22.5)), ["A"]
    )
    assert "ADE by 23" in text
