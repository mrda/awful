# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

from datetime import UTC, datetime

import httpx
import pytest
from conftest import load_fixture, squiggle_transport

from awful import __version__
from awful.squiggle import SquiggleClient, SquiggleError


def test_teams(transport):
    with SquiggleClient(transport=transport) as client:
        teams = client.teams()
    assert len(teams) == 18
    adelaide = next(t for t in teams if t.id == 1)
    assert (adelaide.name, adelaide.abbrev) == ("Adelaide", "ADE")


def test_completed_season(transport):
    with SquiggleClient(transport=transport) as client:
        games = client.games(2026)
    assert all(g.is_complete for g in games)
    opener = next(g for g in games if g.id == 38494)
    assert (opener.round, opener.roundname) == (0, "Opening Round")
    assert (opener.hscore, opener.ascore, opener.winner_id) == (132, 69, opener.hteam_id)
    assert opener.start == datetime(2026, 3, 5, 8, 30, tzinfo=UTC)  # 7:30pm AEDT


def test_draws_have_no_winner(transport):
    with SquiggleClient(transport=transport) as client:
        draws = [g for g in client.games(2026) if g.is_draw]
    assert draws
    assert all(g.winner_id is None for g in draws)


def test_upcoming_season(transport):
    with SquiggleClient(transport=transport) as client:
        games = client.games(2027)
    assert not any(g.is_complete for g in games)
    assert all(g.winner_id is None and g.hscore == 0 for g in games)
    undecided_finals = [g for g in games if g.is_final and g.hteam_id is None]
    assert undecided_finals


def test_sends_user_agent_without_user(monkeypatch):
    monkeypatch.delenv("AWFUL_USER", raising=False)
    requests = []
    with SquiggleClient(transport=squiggle_transport(requests)) as client:
        client.teams()
    assert requests[0].headers["User-Agent"] == f"awful/{__version__}"


def test_user_agent_includes_the_users_email(monkeypatch):
    monkeypatch.setenv("AWFUL_USER", "someone@example.com")
    requests = []
    with SquiggleClient(transport=squiggle_transport(requests)) as client:
        client.teams()
    assert requests[0].headers["User-Agent"] == f"awful/{__version__} (someone@example.com)"


def test_query_params(transport):
    requests = []
    with SquiggleClient(transport=squiggle_transport(requests)) as client:
        client.games(2026)
    assert dict(requests[0].url.params) == {"q": "games", "year": "2026"}


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(503),
        lambda r: httpx.Response(200, content=b"not json"),
        lambda r: httpx.Response(200, json={"unexpected": []}),
        lambda r: (_ for _ in ()).throw(httpx.ConnectError("offline")),
    ],
    ids=["http-error", "bad-json", "wrong-shape", "offline"],
)
def test_errors_raise_squiggle_error(handler):
    with SquiggleClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SquiggleError):
            client.teams()


@pytest.mark.parametrize("change", [{"venue": None}, {"unixtime": None}, {"hscore": "drop"}])
def test_an_incomplete_game_is_a_squiggle_error(change):
    answer = load_fixture("games_2027")
    for field, value in change.items():
        if value == "drop":
            del answer["games"][0][field]
        else:
            answer["games"][0][field] = value
    with (
        SquiggleClient(transport=squiggle_transport(overrides={"games_2027": answer})) as client,
        pytest.raises(SquiggleError, match="incomplete 2027 games"),
    ):
        client.games(2027)
