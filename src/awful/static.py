# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""`awful static`: a copy of the web app as plain files, for any static host (SPEC R38).

The page is the one `awful serve` sends, switched to read saved JSON. Each JSON file is the
web API's answer for the same address, saved ahead of time, so the site and `awful serve`
always agree. The engines' explanations are the same for every round, so they are saved
once (data/engines.json) rather than in every round.

The site is built in a temporary folder beside the target and swapped in only once it is
complete. A target that isn't empty is replaced only if an earlier build left its marker.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path

from awful import __version__
from awful.engines import load_engines
from awful.web import api
from awful.web.api import ApiError
from awful.web.page import index_html

MARKER = ".awful-static"
_BASE = '<base href="/" />'
_DATA = '<meta name="awful-data" content="api" />'
_NOSCRIPT = re.compile(r'(<p class="alert alert-plain" id="noscript">).*?(</p>)', re.S)
_NOSCRIPT_TEXT = "This page needs JavaScript to show awful's tips. Please turn it on and reload."
# GoatCounter's script, at a fixed version so the browser can check it's unchanged
# (https://www.goatcounter.com/help/countjs-versions). app.js counts the views.
_GOATCOUNTER = """\
    <script data-goatcounter="{site}count" data-goatcounter-settings='{{"no_onload": true}}'
            async src="https://gc.zgo.at/count.v5.js" crossorigin="anonymous"
            integrity="sha384-atnOLvQb9t+jTSipvd75X2yginT4PjVbqDdlJAmxMm+wYElFmeR6EmLP5bYeoRVQ"></script>
  </head>"""
_GOATCOUNTER_URL = re.compile(r"https://[A-Za-z0-9.-]+(?::\d+)?/")
_BASE_URL = re.compile(r"/(?:(?!\.+/)[A-Za-z0-9._~-]+/)*")  # no "." or ".." parts


class StaticError(Exception):
    """A build that can't go ahead; the message says why, for the person running it."""


@dataclass(frozen=True)
class BuildResult:
    path: Path
    seasons: int
    rounds: int
    bytes: int


def normalise_base_url(text: str) -> str:
    """`awful` or `/awful` becomes `/awful/`; anything that isn't a plain path is refused."""
    base = "/" + text.strip().strip("/") + "/" if text.strip("/ ") else "/"
    if not _BASE_URL.fullmatch(base):
        raise StaticError(
            f"{text!r} isn't a usable base URL. Use a path such as / or /awful/"
            " (letters, digits, . _ ~ - only)."
        )
    return base


def normalise_goatcounter(text: str) -> str | None:
    """A GoatCounter site's address, ending in a slash; None (no analytics) if it's empty."""
    if not text.strip():
        return None
    url = text.strip().rstrip("/") + "/"
    if not _GOATCOUNTER_URL.fullmatch(url):
        raise StaticError(
            f"{text!r} isn't a GoatCounter address. Use one such as https://example.goatcounter.com/."
        )
    return url


def check_target(out: Path, db_path: Path) -> None:
    """Refuse a target that holds anything other than an earlier build."""
    here = Path.cwd().resolve()
    if out.resolve() == here or out.resolve() in here.parents:
        raise StaticError(f"{out} is the current folder (or holds it). Choose a folder inside it.")
    if out.resolve() in db_path.resolve().parents:
        raise StaticError(f"{out} holds the database. Choose another folder.")
    if out.is_symlink() or (out.exists() and not out.is_dir()):
        raise StaticError(f"{out} isn't a folder.")
    if out.is_dir() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise StaticError(
            f"{out} isn't empty and wasn't made by awful static, so it's left alone."
            " Choose an empty or new folder."
        )


def _json(obj: object) -> str:
    # Sorted keys and fixed separators: the same data always gives the same bytes.
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def page(base_url: str, now: datetime | None = None, goatcounter: str | None = None) -> str:
    """The web page, set to read saved files under `base_url`; `now` is the build time.
    With `goatcounter` (a GoatCounter site's address), its page views are counted there."""
    html = index_html(now)  # asset links carry a version, so updates are never half-cached
    if _BASE not in html or _DATA not in html or not _NOSCRIPT.search(html):
        # the page and this module must agree
        raise RuntimeError("index.html is missing its <base>, awful-data or noscript tag")
    html = _NOSCRIPT.sub(lambda m: m[1] + _NOSCRIPT_TEXT + m[2], html)  # not the CLI hint
    if goatcounter:
        html = html.replace("  </head>", _GOATCOUNTER.format(site=goatcounter), 1)
    return html.replace(_BASE, f'<base href="{base_url}" />').replace(
        _DATA, '<meta name="awful-data" content="static" />'
    )


def build(
    db_path: Path,
    out: Path,
    base_url: str = "/",
    *,
    goatcounter: str = "",
    now: datetime | None = None,
    on_round: Callable[[int, int], None] | None = None,
) -> BuildResult:
    """Build the site into `out`, replacing an earlier build there. Never writes the database."""
    base_url = normalise_base_url(base_url)
    counter = normalise_goatcounter(goatcounter)
    check_target(out, db_path)  # messages name the folder as it was given
    out = Path(os.path.abspath(out))
    try:
        conn = api.open_readonly(db_path)
    except ApiError as exc:
        raise StaticError(exc.message) from None
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f".{out.name}-", dir=out.parent))
        try:
            digest = hashlib.sha256(db_path.read_bytes()).hexdigest()
            now = now or datetime.now(UTC)
            result = _write(conn, work, digest, page(base_url, now, counter), now, on_round)
            _swap(work, out)
        except BaseException:
            shutil.rmtree(work, ignore_errors=True)
            raise
    finally:
        conn.close()
    return BuildResult(out, result.seasons, result.rounds, result.bytes)


def _write(conn, site: Path, database: str, html: str, now: datetime, on_round) -> BuildResult:
    def write(relative: str, text: str) -> None:
        path = site / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    engines = load_engines(conn)
    seasons = api.seasons(conn)
    write(MARKER, "Made by awful static. awful static may replace this whole folder.\n")
    write(
        "data/build.json",
        _json(
            {
                "built": now.isoformat(timespec="seconds"),
                "version": __version__,
                "database": database,  # which data this is, for the publishing workflow
            }
        ),
    )
    write("data/seasons.json", _json(seasons))
    write("data/engines.json", _json(api.explanations(engines)))
    write("data/results.json", _json(api.results(conn, engines)))
    rounds = 0
    by_year = {}
    for season in seasons["seasons"]:
        year = season["year"]
        predictions = api.season_predictions(conn, year, engines)  # once, for every round
        by_year[year] = predictions
        for rnd in season["rounds"]:
            number = rnd["number"]
            if on_round:
                on_round(year, number)
            detail = api.round_detail(conn, year, number, engines, predictions)
            del detail["explanations"]  # saved once, in data/engines.json
            if not seasons["odds"]:  # unused then, and they'd change with the build's date
                del detail["odds_stale"], detail["odds_timing"]
            write(f"data/rounds/{year}/{number}.json", _json(detail))
            ladder = api.ladder_detail(conn, year, number, engines, predictions)
            write(f"data/ladder/{year}/{number}.json", _json(ladder))
            write(f"{year}/{number}/index.html", html)
            rounds += 1
        write(f"data/gauntlet/{year}.json", _json(api.gauntlet_season(conn, year, engines)))
        write(f"data/teams/{year}.json", _json(api.team_results(conn, year, engines, predictions)))
    write("data/tips.json", _json(api.tips(conn, engines, by_year)))
    write("index.html", html)
    write("404.html", html)  # the page opens on the current round for an unknown address
    static = files("awful.web").joinpath("static")
    (site / "static").mkdir()
    for name in (
        "app.css",
        "app.js",
        "favicon.svg",
        "apple-touch-icon.png",
        "crow.jpg",
        "barlow-condensed-700.woff2",  # the scoreboard's face (SIL Open Font License)
        "barlow-condensed-OFL.txt",
        "caveat-700.woff2",  # the handwriting on played tips (SIL Open Font License)
        "caveat-OFL.txt",
    ):
        (site / "static" / name).write_bytes(static.joinpath(name).read_bytes())
    size = sum(p.stat().st_size for p in site.rglob("*") if p.is_file())
    return BuildResult(site, len(seasons["seasons"]), rounds, size)


def _swap(work: Path, out: Path) -> None:
    """Put the finished build at `out`, removing the earlier build only once it's moved aside."""
    work.chmod(0o755)  # mkdtemp makes it private; a site is for reading
    if not out.exists():
        work.rename(out)
        return
    old = out.with_name(f".{out.name}-old-{os.getpid()}")
    out.rename(old)
    try:
        work.rename(out)
    except BaseException:
        old.rename(out)
        raise
    shutil.rmtree(old)
