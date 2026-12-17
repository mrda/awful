# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import json
from pathlib import Path

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "squiggle"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def squiggle_transport(
    requests: list[httpx.Request] | None = None,
    overrides: dict[str, dict | Exception] | None = None,
) -> httpx.MockTransport:
    """Serve saved Squiggle responses; never touches the network.

    Responses are keyed "teams" or "games_<year>". `overrides` replaces a response with
    other JSON, or raises an exception for it. Seasons with no fixture return no games.
    """
    overrides = overrides or {}

    def handler(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        q = request.url.params.get("q")
        name = "teams" if q == "teams" else f"games_{request.url.params.get('year')}"
        if name in overrides:
            override = overrides[name]
            if isinstance(override, Exception):
                raise override
            return httpx.Response(200, json=override)
        path = FIXTURES / f"{name}.json"
        if not path.exists():
            return httpx.Response(200, json={q: []})
        return httpx.Response(200, content=path.read_bytes())

    return httpx.MockTransport(handler)


def requested_years(requests: list[httpx.Request]) -> list[int]:
    return [int(r.url.params["year"]) for r in requests if r.url.params.get("q") == "games"]


@pytest.fixture
def transport():
    return squiggle_transport()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail loudly if any test tries a real HTTP request."""

    def blocked(*args, **kwargs):
        raise RuntimeError("tests must not use the network")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)


@pytest.fixture(autouse=True)
def isolated_data_home(monkeypatch, tmp_path):
    """Keep the default database out of the real home directory."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("AWFUL_USER", raising=False)
    # Never pick up the developer's own .awful_user file from the working folder.
    monkeypatch.setattr("awful.config.user_file_folder", lambda: tmp_path / "cwd")
