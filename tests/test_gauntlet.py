# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Gauntlet: one team to win each round, each team once only (SPEC R56)."""

import itertools
import random
from dataclasses import replace

import pytest
from builders import ANTS, BEES, CATS, DOGS, TEAMS, game, known, store
from rich.console import Console
from typer.testing import CliRunner

from awful import db, gauntlet
from awful.cli import app
from awful.gauntlet import Fixture, GauntletRound, Pick, Season, assign, plan, run, survived
from awful.render import gauntlet_view
from awful.web import api
from awful.web.api import ApiError


def rnd(number, ratings, *games):
    """A round between teams rated `ratings` in points, with no ground advantage."""
    fixtures = [Fixture(g, 0.0, None) for g in games]
    return GauntletRound(number, f"Round {number}", fixtures, ratings)


def season(rounds, start=0, current=0):
    return Season(2026, rounds, [ANTS, BEES, CATS, DOGS], start, current, False)


def test_assign_finds_the_cheapest_matching():
    rng = random.Random(1)
    for rows, columns in ((1, 1), (2, 4), (4, 4), (5, 6)):
        for _ in range(20):
            cost = [[rng.random() for _ in range(columns)] for _ in range(rows)]
            chosen = assign(cost)
            assert len(set(chosen)) == rows
            best = min(
                sum(row[c] for row, c in zip(cost, order, strict=True))
                for order in itertools.permutations(range(columns), rows)
            )
            assert sum(row[c] for row, c in zip(cost, chosen, strict=True)) == pytest.approx(best)


def test_the_plan_saves_a_strong_team_for_when_it_is_needed():
    # Ants (rated 40) are safest now, but next round is hopeless without them.
    ratings = {ANTS: 40.0, BEES: 35.0, CATS: -30.0, DOGS: -30.0}
    now = rnd(1, ratings, game(2026, 1, ANTS, CATS), game(2026, 1, BEES, DOGS))
    later = rnd(2, ratings, game(2026, 2, ANTS, BEES), game(2026, 2, CATS, DOGS))
    hopeless = replace(later, fixtures=[Fixture(game(2026, 2, ANTS, DOGS), 0.0, None)])
    picks = plan(season([now, hopeless]), 0, 0)
    assert [p.team_id for p in picks] == [BEES, ANTS]
    assert [p.planned for p in picks] == [False, True]


def test_used_teams_and_byes_are_left_out():
    ratings = {ANTS: 40.0, BEES: 0.0, CATS: 10.0, DOGS: 0.0}
    one = rnd(1, ratings, game(2026, 1, ANTS, BEES))  # Cats and Dogs have a bye
    assert [p.team_id for p in plan(season([one]), 0, 0, {ANTS})] == [BEES]
    assert plan(season([one]), 0, 0, {ANTS, BEES})[0].team_id is None
    assert plan(season([one]), 0, 0, {ANTS, BEES, CATS, DOGS}) == []


def test_betting_odds_are_used_only_for_the_round_being_picked():
    g = game(2026, 1, ANTS, BEES)
    priced = GauntletRound(1, "Round 1", [Fixture(g, 0.0, 0.9)], {ANTS: 0.0, BEES: 0.0})
    s = season([priced, priced])
    assert gauntlet.chances(s, 0, 0) == {ANTS: 0.9, BEES: pytest.approx(0.1)}
    assert gauntlet.chances(s, 1, 0) == {ANTS: 0.5, BEES: 0.5}


def played(number, home, away, hscore, ascore):
    ratings = {ANTS: 30.0, BEES: 20.0, CATS: 10.0, DOGS: -30.0}
    return rnd(number, ratings, game(2026, number, home, away, hscore, ascore))


def test_the_run_ends_at_the_first_pick_that_does_not_win_but_picking_goes_on():
    s = season(
        [
            played(1, ANTS, DOGS, 90, 60),
            played(2, BEES, DOGS, 70, 70),
            played(3, CATS, DOGS, 90, 60),
        ],
        current=2,
    )
    picks = run(s, 2)
    assert [(p.team_id, p.correct) for p in picks] == [(ANTS, True), (BEES, False), (CATS, True)]
    count, out = survived(picks)
    assert (count, known(out).index) == (1, 1)  # the draw knocked it out
    # As round 1 showed it, the later results weren't known.
    assert [p.correct for p in run(s, 0)] == [True, None, None]
    assert survived(run(s, 0)) == (1, None)


def test_survived_counts_only_rounds_played():
    assert survived([Pick(0, ANTS, 0.9, False)]) == (0, None)


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "awful.db")
    pairs = [(ANTS, BEES, CATS, DOGS), (ANTS, CATS, BEES, DOGS), (ANTS, DOGS, BEES, CATS)] * 2
    games = []
    for number, (a, b, c, d) in enumerate(pairs, start=1):
        results = ((100, 60), (90, 70)) if number <= 3 else ((), ())
        games += [
            game(2026, number, a, b, *results[0]),
            game(2026, number, c, d, *results[1], day=1),
        ]
    store(connection, games)
    yield connection
    connection.close()


def test_a_season_starts_with_a_round_for_every_team(conn):
    s = known(gauntlet.season(conn, 2026))
    assert [r.number for r in s.rounds] == [1, 2, 3, 4, 5, 6]
    assert (s.start, s.current) == (2, 3)  # four teams: the last four rounds
    assert gauntlet.season(conn, 2025) is None


def test_a_pick_does_not_change_once_its_round_is_under_way(conn):
    before = known(gauntlet.season(conn, 2026))
    first = next(g for g in db.season_games(conn, 2026) if g.round == 4)
    conn.execute(
        "UPDATE games SET complete = 100, hscore = 10, ascore = 150, winner_id = ? WHERE id = ?",
        (first.ateam_id, first.id),
    )
    after = known(gauntlet.season(conn, 2026))
    assert after.current == 3
    assert after.rounds[3].ratings == before.rounds[3].ratings
    assert after.rounds[4].ratings != before.rounds[4].ratings
    assert run(after, 3)[1].team_id == run(before, 3)[1].team_id


@pytest.mark.parametrize(("moved_to", "current"), [(None, 2), (5, 3)])
def test_a_postponed_game_does_not_hold_up_the_next_round(conn, moved_to, current):
    games = {r: [g for g in db.season_games(conn, 2026) if g.round == r] for r in (3, 5)}
    start = games[moved_to or 3][-1].start
    conn.execute(
        "UPDATE games SET complete = 0, winner_id = NULL, start_unix = ? WHERE id = ?",
        (int(start.timestamp()), games[3][-1].id),
    )
    assert known(gauntlet.season(conn, 2026)).current == current


def test_every_round_has_a_different_team(conn):
    s = known(gauntlet.season(conn, 2026))
    for view in range(len(s.rounds)):
        picks = run(s, view)
        assert [p.index for p in picks] == [2, 3, 4, 5]
        assert len({p.team_id for p in picks}) == 4


def shown(conn, view, width=80):
    console = Console(width=width, record=True)
    teams = {t.id: t for t in TEAMS}
    console.print(gauntlet_view(known(gauntlet.season(conn, 2026)), view, teams))
    return console.export_text()


def test_the_terminal_view(conn):
    assert "Starts in Round 3" in shown(conn, 0)
    text = shown(conn, 3)
    assert "2026 · Round 4 · Gauntlet" in text
    assert "Survived: 1 round" in text
    assert "▸ 4" in text
    assert text.count("Teams left after this round: ") == 1
    planned = shown(conn, 5)  # only rounds 3 and 4 have been picked
    names = planned.split("Teams not used yet: ")[1].splitlines()[0]
    assert len(names.split(", ")) == 2


def test_a_narrow_terminal_shortens_only_the_teams(conn):
    text = shown(conn, 3, width=20)
    assert "▸ 4" in text
    assert "Chance" in text
    assert "✓" in text
    assert "…" in text


def test_the_api_sends_what_the_page_needs(conn):
    body = api.gauntlet_season(conn, 2026)
    assert (body["start"], body["current"], body["odds"]) == (2, 3, False)
    assert [t["name"] for t in body["teams"]] == ["Ants", "Bees", "Cats", "Dogs"]
    assert body["rounds"][0]["games"][0]["scores"] == [100, 60]
    assert body["rounds"][5]["games"][0]["scores"] is None
    with pytest.raises(ApiError):
        api.gauntlet_season(conn, 1999)


def test_a_year_alone_shows_the_round_the_season_is_up_to(conn, tmp_path):
    conn.commit()  # the command opens the database for itself

    def awful(*args):
        return CliRunner().invoke(app, ["--db", str(tmp_path / "awful.db"), *args])

    result = awful("gauntlet", "2026")
    assert result.exit_code == 0, result.output
    assert "2026 · Round 4 · Gauntlet" in result.output
    assert "2026 · Round 3 · Gauntlet" in awful("gauntlet", "2026", "3").output
    missing = awful("gauntlet", "1999")
    assert missing.exit_code == 1
    assert "No 1999 season in the local data" in missing.output
    for command in (["round"], ["streak"], ["social", "predict"], ["social", "score"]):
        result = awful(*command, "2026")
        assert result.exit_code == 2
        assert "2026 is a year, so add a round" in result.output
