import json
from pathlib import Path

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "squiggle"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def squiggle_transport(requests: list[httpx.Request] | None = None) -> httpx.MockTransport:
    """Serve saved Squiggle responses; never touches the network."""

    def handler(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        q = request.url.params.get("q")
        name = "teams" if q == "teams" else f"games_{request.url.params.get('year')}"
        path = FIXTURES / f"{name}.json"
        if not path.exists():
            return httpx.Response(200, json={q: []})
        return httpx.Response(200, content=path.read_bytes())

    return httpx.MockTransport(handler)


@pytest.fixture
def transport():
    return squiggle_transport()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail loudly if any test tries a real HTTP request."""

    def blocked(*args, **kwargs):
        raise RuntimeError("tests must not use the network")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
