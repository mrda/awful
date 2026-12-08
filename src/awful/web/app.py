# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The Starlette application behind `awful serve` (SPEC R30)."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from awful import __version__


def _index(request: Request) -> HTMLResponse:
    html = files("awful.web").joinpath("static", "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html)


def _health(request: Request) -> JSONResponse:
    db_path: Path = request.app.state.db_path
    return JSONResponse({"status": "ok", "version": __version__, "database": db_path.exists()})


def create_app(db_path: Path) -> Starlette:
    """The app, reading the database at `db_path`. It never writes to it or syncs."""
    app = Starlette(routes=[Route("/", _index), Route("/api/health", _health)])
    app.state.db_path = db_path
    return app
