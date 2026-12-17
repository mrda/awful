# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import hashlib
import re
import socket
from importlib.resources import files

from starlette.testclient import TestClient
from typer.testing import CliRunner

from awful import __version__
from awful.cli import app
from awful.web.app import create_app
from awful.web.page import asset_version

runner = CliRunner()


def test_index_serves_the_page(tmp_path):
    client = TestClient(create_app(tmp_path / "awful.db"))
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert ">awful</a></h1>" in response.text


def test_health_reports_version_and_database(tmp_path):
    db_path = tmp_path / "awful.db"
    client = TestClient(create_app(db_path))
    assert client.get("/api/health").json() == {
        "status": "ok",
        "version": __version__,
        "database": False,
    }
    db_path.write_bytes(b"")
    assert client.get("/api/health").json()["database"] is True


def test_serve_needs_a_database(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "none.db"), "serve"])
    assert result.exit_code == 1
    assert "No database" in result.output


def test_serve_reports_a_busy_port(tmp_path):
    (tmp_path / "awful.db").write_bytes(b"")
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        result = runner.invoke(
            app, ["--db", str(tmp_path / "awful.db"), "serve", "--port", str(port)]
        )
    assert result.exit_code == 1
    assert f"Couldn't listen on 127.0.0.1:{port}" in result.output


def test_serve_opens_the_page_only_with_open(tmp_path, monkeypatch):
    from awful import cli

    opened = []
    monkeypatch.setattr(cli, "_open_when_ready", lambda url, host, port: opened.append(url))
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: None)
    db_path = tmp_path / "awful.db"
    from awful import db as awful_db

    awful_db.connect(db_path).close()
    runner.invoke(app, ["--db", str(db_path), "serve", "--port", "8123"])
    assert opened == []
    result = runner.invoke(app, ["--db", str(db_path), "serve", "--port", "8123", "--open"])
    assert result.exit_code == 0
    assert opened == ["http://127.0.0.1:8123"]


def test_page_defaults_to_the_server_at_the_root(tmp_path):
    # awful serve sends the page as is: data from the API, site at "/" (R30, R38).
    page = TestClient(create_app(tmp_path / "awful.db")).get("/").text
    assert '<base href="/" />' in page
    assert '<meta name="awful-data" content="api" />' in page


def test_page_links_its_assets_relative_to_the_base(tmp_path):
    # Relative links let the static site live under a sub-path such as /awful/ (R38).
    page = TestClient(create_app(tmp_path / "awful.db")).get("/").text
    for attr, name in [
        ("href", "app.css"),
        ("href", "favicon.svg"),
        ("href", "apple-touch-icon.png"),
        ("src", "app.js"),
    ]:
        assert f'{attr}="static/{name}?v={asset_version(name)}"' in page
    assert '"/static/' not in page


def test_asset_versions_follow_the_files_contents():
    # A changed file gets a new link, so browsers never mix new data with old code.
    static = files("awful.web").joinpath("static")
    for name in ("app.css", "app.js"):
        digest = hashlib.sha256(static.joinpath(name).read_bytes()).hexdigest()
        assert asset_version(name) == digest[:12]
    assert asset_version("app.css") != asset_version("app.js")


def test_versioned_assets_are_served(tmp_path):
    client = TestClient(create_app(tmp_path / "awful.db"))
    response = client.get(f"/static/app.js?v={asset_version('app.js')}")
    assert response.status_code == 200 and "awful-data" in response.text


def test_round_addresses_serve_the_page_and_its_assets(tmp_path):
    client = TestClient(create_app(tmp_path / "awful.db"))
    for path in ("/2026/6", "/2026/6/"):
        response = client.get(path)
        assert response.status_code == 200
        assert ">awful</a></h1>" in response.text
    # From /2026/6 the base href resolves static/app.js to /static/app.js.
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/favicon.svg").headers["content-type"].startswith("image/svg+xml")
    assert client.get("/static/apple-touch-icon.png").headers["content-type"] == "image/png"


def test_page_has_the_copyright_footer(tmp_path):
    from datetime import datetime

    from awful.config import MELBOURNE
    from awful.web.page import index_html

    year = datetime.now(MELBOURNE).year
    html = TestClient(create_app(tmp_path / "awful.db")).get("/").text
    text = re.sub(r"<[^>]+>", "", html)  # the name is a link
    assert f"© Copyright {year}, Michael Davies. Version {__version__}" in text
    assert '<a class="author-link" href="https://michaeldavies.org"' in html
    assert "{{" not in html
    # The year is Melbourne's: just after midnight on 1 January there, it's already new.
    late = datetime.fromisoformat("2026-12-31T13:30:00+00:00")  # 00:30 on 1 Jan in Melbourne
    assert "© Copyright 2027," in index_html(late)


def test_the_scoreboard_font_is_served(tmp_path):
    client = TestClient(create_app(tmp_path / "awful.db"))
    response = client.get("/static/barlow-condensed-700.woff2")
    assert response.status_code == 200 and response.content[:4] == b"wOF2"
