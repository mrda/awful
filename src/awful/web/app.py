# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The Starlette application behind `awful serve` (SPEC R30)."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from awful import __version__, odds
from awful.web import api
from awful.web.api import ApiError
from awful.web.page import index_html

# Says which data an answer came from, so a page left open notices an update.
DATA_HEADER = "X-Awful-Data"


def _static_dir() -> str:
    return str(files("awful.web").joinpath("static"))


def _index(request: Request) -> HTMLResponse:
    return HTMLResponse(index_html())


def _health(request: Request) -> JSONResponse:
    db_path: Path = request.app.state.db_path
    return JSONResponse({"status": "ok", "version": __version__, "database": db_path.exists()})


def _api_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)  # only registered for ApiError
    return JSONResponse({"error": exc.message}, status_code=exc.status)


def _seasons(request: Request) -> JSONResponse:
    stamp = str(_data_stamp(request))
    with _connection(request) as conn:
        return JSONResponse(api.seasons(conn), headers={DATA_HEADER: stamp})


def _round(request: Request) -> JSONResponse:
    year, number = request.path_params["year"], request.path_params["number"]
    stamp = str(_data_stamp(request))
    with _connection(request) as conn:
        return JSONResponse(api.round_detail(conn, year, number), headers={DATA_HEADER: stamp})


def _ladder(request: Request) -> JSONResponse:
    year, number = request.path_params["year"], request.path_params["number"]
    with _connection(request) as conn:
        return JSONResponse(api.ladder_detail(conn, year, number))


def _team_results(request: Request) -> JSONResponse:
    year = request.path_params["year"]
    return _cached(request, f"teams/{year}", lambda conn: api.team_results(conn, year))


def _gauntlet(request: Request) -> JSONResponse:
    year = request.path_params["year"]
    return _cached(request, f"gauntlet/{year}", lambda conn: api.gauntlet_season(conn, year))


def _cached(request: Request, name: str, answer) -> JSONResponse:
    """`answer(conn)`, kept until the database changes (awful update, or a new committed
    copy) or the betting odds do (awful update-odds): replaying every season takes a second
    or two."""
    key = _data_stamp(request)
    cached = request.app.state.cache.get(name)
    if key is None or cached is None or cached[0] != key:
        with _connection(request) as conn:
            cached = (key, answer(conn))
        request.app.state.cache[name] = cached
    return JSONResponse(cached[1])


def _data_stamp(request: Request) -> tuple | None:
    """What changes when the game database or the odds do; None without a database."""
    db_path: Path = request.app.state.db_path
    game_data = _stamp(db_path)
    if game_data is None:
        return None
    return (
        game_data,
        _stamp(odds.historical_db_path(db_path)),
        _stamp(odds.odds_db_path(db_path)),
    )


def _stamp(path: Path) -> tuple[int, int] | None:
    """What changes when a file does; None if it isn't there."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _results(request: Request) -> JSONResponse:
    return _cached(request, "results", api.results)


def _tips(request: Request) -> JSONResponse:
    return _cached(request, "tips", api.tips)


def _connection(request: Request):
    return _Closing(api.open_readonly(request.app.state.db_path))


class _Closing:
    def __init__(self, conn) -> None:
        self.conn = conn

    def __enter__(self):
        return self.conn

    def __exit__(self, *exc) -> None:
        self.conn.close()


def create_app(db_path: Path) -> Starlette:
    """The app, reading the database at `db_path`. It never writes to it or syncs."""
    app = Starlette(
        routes=[
            Route("/", _index),
            Route("/{year:int}/{number:int}", _index),  # the page itself, for a given round
            Route("/api/health", _health),
            Route("/api/seasons", _seasons),
            Route("/api/rounds/{year:int}/{number:int}", _round),
            Route("/api/ladder/{year:int}/{number:int}", _ladder),
            Route("/api/results", _results),
            Route("/api/tips", _tips),
            Route("/api/teams/{year:int}", _team_results),
            Route("/api/gauntlet/{year:int}", _gauntlet),
            Mount("/static", StaticFiles(directory=_static_dir()), name="static"),
        ],
        exception_handlers={ApiError: _api_error},
    )
    app.state.db_path = db_path
    app.state.cache = {}  # name -> (the databases' stamps, answer), for /api/results and /api/tips
    return app
