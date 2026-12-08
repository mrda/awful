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
