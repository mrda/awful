# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The learned ground advantage (SPEC R41) and `awful grounds` (R42)."""

from datetime import UTC, datetime

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from typer.testing import CliRunner

from awful import db, grounds
from awful.cli import app
from awful.grounds import GroundModel

runner = CliRunner()
TEAMS = (ANTS, BEES, CATS, DOGS)
OVAL = {ANTS: "Ants Oval", BEES: "Bees Oval", CATS: "Cats Oval", DOGS: "Dogs Oval"}
PAIRS = [(ANTS, BEES), (CATS, DOGS), (ANTS, CATS), (BEES, DOGS), (ANTS, DOGS), (BEES, CATS)]


def fixture_games(years, edge, strength=None, rounds=24):
    """Every pair meets each way; the home team wins by its edge at its own oval (plus
    the strength gap). `edge(year, team)` and `strength(year, team)` give points."""
    strength = strength or (lambda _year, _team: 0.0)
    games = []
    for year in years:
        for rnd in range(1, rounds + 1):
            for day, (a, b) in enumerate(PAIRS[rnd % 3 * 2 : rnd % 3 * 2 + 2]):
                home, away = (a, b) if rnd % 2 else (b, a)
                margin = edge(year, home) + strength(year, home) - strength(year, away)
                hs = 80 + round(margin / 2)
                as_ = 80 - (round(margin) - round(margin / 2))
                games.append(game(year, rnd, home, away, hs, as_, venue=OVAL[home], day=day))
    return games


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "awful.db")
    yield conn
    conn.close()


def latest(conn):
    return GroundModel(conn).latest(datetime(2030, 1, 1, tzinfo=UTC))


def test_recovers_planted_edges(conn, monkeypatch):
    # With barely any pull towards the league edge, the fit should find the truth.
    monkeypatch.setattr(grounds, "CLUB_PRIOR_GAMES", 0.01)
    planted = {ANTS: 20.0, BEES: 10.0, CATS: 10.0, DOGS: 0.0}
    store(conn, fixture_games(range(2019, 2025), lambda _y, t: planted[t]))
    fit = latest(conn)
    assert fit.seasons == [2019, 2020, 2021, 2022, 2023, 2024]
    edges = {team: fit.edge(team, OVAL[team]) for team in TEAMS}
    assert edges[ANTS] > edges[BEES] > edges[DOGS]
    assert edges[ANTS] == pytest.approx(20, abs=3)
    assert edges[DOGS] == pytest.approx(0, abs=3)
    # Nobody's at home at another club's oval.
    assert fit.edge(ANTS, OVAL[BEES]) == 0.0
    assert fit.ground(ANTS, BEES, OVAL[ANTS]) == pytest.approx(edges[ANTS])


def test_team_strength_isnt_mistaken_for_home_advantage(conn):
    # Ants are much stronger, but no club gains anything from its ground.
    store(
        conn,
        fixture_games(
            range(2019, 2025), lambda _y, _t: 0.0, strength=lambda _y, t: 15.0 * (t == ANTS)
        ),
    )
    fit = latest(conn)
    for team in TEAMS:
        assert fit.edge(team, OVAL[team]) == pytest.approx(0, abs=1.5)


def test_shrinkage_pulls_club_edges_towards_the_league(conn):
    planted = {ANTS: 20.0, BEES: 10.0, CATS: 10.0, DOGS: 0.0}
    store(conn, fixture_games(range(2019, 2025), lambda _y, t: planted[t]))
    fit = latest(conn)
    edges = {team: fit.edge(team, OVAL[team]) for team in TEAMS}
    assert edges[ANTS] > edges[BEES] > edges[DOGS]
    assert fit.league < edges[ANTS] < 20 and 0 < edges[DOGS] < fit.league
    assert fit.league == pytest.approx(10, abs=1.5)  # the clubs' average


def test_small_samples_stay_near_the_league_edge(conn):
    games = fixture_games(range(2019, 2025), lambda _y, t: 8.0)
    # Dogs play six games at a second ground, winning hugely there.
    for i in range(6):
        games.append(game(2024, 30 + i, DOGS, BEES, 140, 60, venue="Far Oval"))
    store(conn, games)
    fit = latest(conn)
    assert fit.is_home(DOGS, "Far Oval")
    far = fit.edge(DOGS, "Far Oval")
    assert fit.league < far < fit.league + 40  # pulled well short of the raw +80


def test_home_grounds_need_enough_games(conn):
    games = fixture_games(range(2023, 2025), lambda _y, _t: 5.0)
    games += [game(2024, 40 + i, ANTS, BEES, 90, 60, venue="Rare Oval") for i in range(4)]
    store(conn, games)
    fit = latest(conn)
    assert fit.is_home(ANTS, OVAL[ANTS])
    assert not fit.is_home(ANTS, "Rare Oval")  # four games is below MIN_HOME_GAMES


def test_a_club_without_enough_games_uses_its_listed_grounds(conn, monkeypatch):
    monkeypatch.setitem(grounds.HOME_GROUNDS, "Ants", frozenset({"Listed Oval"}))
    store(conn, [game(2024, 1, ANTS, BEES, 90, 60, venue="Listed Oval")])
    fit = latest(conn)
    assert fit.is_home(ANTS, "Listed Oval")
    assert [(venue, games) for venue, _, games in fit.grounds(ANTS)] == [("Listed Oval", 1)]


def test_only_games_before_the_round_count(conn):
    store(conn, fixture_games(range(2023, 2025), lambda _y, t: 10.0 * (t == ANTS)))
    model = GroundModel(conn)
    first = db.season_games(conn, 2024)
    round10 = [g for g in first if g.round == 10]
    before = model.at(2024, 10, round10[-1].start)
    # The second game of round 10 uses the same results as the first: none of round 10.
    assert before is model.at(2024, 10, round10[0].start)

    # Rewrite every result from round 10 on: the fit for round 10 doesn't change.
    rewritten = [
        g if g.round < 10 else game(2024, g.round, g.hteam_id, g.ateam_id, 60, 140, venue=g.venue)
        for g in first
    ]
    db.replace_season(conn, 2024, rewritten)
    after = GroundModel(conn).at(2024, 10, round10[0].start)
    assert after.league == pytest.approx(before.league)
    assert after.extra == pytest.approx(before.extra)


def test_follows_the_data_when_an_edge_changes(conn):
    # Ants' ground is worth 25 points until 2022, then nothing.
    store(conn, fixture_games(range(2017, 2027), lambda y, t: 25.0 * (t == ANTS and y < 2022)))
    model = GroundModel(conn)
    then = model.at(2022, 1, datetime(2022, 3, 1, tzinfo=UTC)).edge(ANTS, OVAL[ANTS])
    now = model.latest(datetime(2027, 1, 1, tzinfo=UTC)).edge(ANTS, OVAL[ANTS])
    assert then > 10
    assert now < then / 2


def test_window_drops_old_seasons(conn):
    store(conn, fixture_games(range(2015, 2025), lambda _y, _t: 5.0, rounds=4))
    fit = latest(conn)
    assert fit.seasons == list(range(2025 - grounds.WINDOW, 2025))


def test_no_results_falls_back_to_starting_values(conn):
    fit = latest(conn)
    assert fit.league == grounds.LEAGUE_START and fit.travel == grounds.TRAVEL_START
    assert fit.seasons == []


@pytest.fixture
def stored(tmp_path):
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    store(conn, fixture_games(range(2023, 2025), lambda _y, t: 10.0 * (t == ANTS)))
    conn.commit()
    conn.close()
    return path


@pytest.mark.parametrize("width", ["60", "100"])
def test_grounds_command(stored, width):
    result = runner.invoke(app, ["--db", str(stored), "grounds"], env={"COLUMNS": width})
    assert result.exit_code == 0, result.output
    out = result.output
    assert "Ground advantage" in out and "seasons 2023–2024" in out
    assert "League edge" in out and "Ants Oval" in out and "Dogs Oval" in out
    assert max(len(line.rstrip()) for line in out.splitlines()) <= int(width)


def test_grounds_command_one_club(stored):
    result = runner.invoke(app, ["--db", str(stored), "grounds", "ant"])
    assert result.exit_code == 0, result.output
    assert "Ants Oval" in result.output and "Bees Oval" not in result.output


def test_grounds_command_unknown_club(stored):
    result = runner.invoke(app, ["--db", str(stored), "grounds", "Wombats"])
    assert result.exit_code == 1
    assert "No club called 'Wombats'" in result.output


# --- engines with the learned advantage switched on --------------------------------


@pytest.fixture
def learned(conn, monkeypatch):
    from awful.engines import elo, home_ground, margin_rating

    for module in (elo, home_ground, margin_rating):
        monkeypatch.setattr(module, "LEARNED_GROUND", True)
    planted = {ANTS: 20.0, BEES: 0.0, CATS: 0.0, DOGS: 0.0}
    store(conn, fixture_games(range(2023, 2025), lambda _y, t: planted[t]))
    return conn


def matchup(home, away, venue):
    from awful.engines import Matchup

    return Matchup(2025, 1, home, away, venue, datetime(2025, 3, 20, tzinfo=UTC))


def test_home_ground_tips_the_bigger_learned_edge(learned):
    from awful.engines.home_ground import HomeGroundEngine

    engine = HomeGroundEngine(learned)
    fit = GroundModel(learned).at(2025, 1, datetime(2025, 3, 20, tzinfo=UTC))
    tip = known(engine.predict(matchup(BEES, ANTS, OVAL[ANTS])))  # Ants away, but at their oval
    assert tip.winner_id == ANTS
    assert tip.margin == pytest.approx(fit.edge(ANTS, OVAL[ANTS]))
    assert engine.predict(matchup(BEES, CATS, "Neutral Oval")) is None  # no edge: abstains


def test_elo_and_margin_rating_use_the_learned_advantage(learned):
    from awful.engines.elo import POINTS_PER_RATING, EloEngine
    from awful.engines.margin_rating import MarginRatingEngine

    fit = GroundModel(learned).at(2025, 1, datetime(2025, 3, 20, tzinfo=UTC))
    at_ants = matchup(ANTS, BEES, OVAL[ANTS])
    when = (2025, 1, at_ants.start)
    elo_engine = EloEngine(learned)
    assert elo_engine._advantage(ANTS, BEES, OVAL[ANTS], when) == pytest.approx(
        fit.advantage(ANTS, BEES, OVAL[ANTS]) / POINTS_PER_RATING
    )
    assert elo_engine.predict(at_ants).winner_id == ANTS
    mr_engine = MarginRatingEngine(learned)
    assert mr_engine.predict(at_ants).winner_id == ANTS
    neutral = known(mr_engine.predict(matchup(ANTS, BEES, "Neutral Oval")))
    assert known(neutral.margin) < known(known(mr_engine.predict(at_ants)).margin)
