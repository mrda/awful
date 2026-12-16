# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import socket

from starlette.testclient import TestClient
from typer.testing import CliRunner

from awful import __version__
from awful.cli import app
from awful.web.app import create_app

runner = CliRunner()


def test_index_serves_the_page(tmp_path):
    client = TestClient(create_app(tmp_path / "awful.db"))
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<h1>awful</h1>" in response.text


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
    assert 'href="static/app.css"' in page
    assert 'href="static/favicon.svg"' in page
    assert 'href="static/apple-touch-icon.png"' in page
    assert 'src="static/app.js"' in page
    assert '"/static/' not in page


def test_round_addresses_serve_the_page_and_its_assets(tmp_path):
    client = TestClient(create_app(tmp_path / "awful.db"))
    for path in ("/2026/6", "/2026/6/"):
        response = client.get(path)
        assert response.status_code == 200
        assert "<h1>awful</h1>" in response.text
    # From /2026/6 the base href resolves static/app.js to /static/app.js.
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/favicon.svg").headers["content-type"].startswith("image/svg+xml")
    assert client.get("/static/apple-touch-icon.png").headers["content-type"] == "image/png"
