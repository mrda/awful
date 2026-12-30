# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import hashlib
import json
import re
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from builders import ANTS, BEES, CATS, DOGS, game, known, store
from typer.testing import CliRunner

from awful import __version__, db
from awful.cli import app
from awful.static import MARKER, StaticError, build, normalise_base_url, normalise_goatcounter
from awful.web import api
from awful.web.page import asset_version

runner = CliRunner()
WHEN = datetime(2026, 12, 16, 3, 54, tzinfo=UTC)


@pytest.fixture
def db_path(tmp_path):
    """2025: one round played. 2026: rounds 1-2 played, round 3 live, round 4 to come."""
    path = tmp_path / "awful.db"
    conn = db.connect(path)
    live = replace(game(2026, 3, CATS, DOGS), hscore=40, ascore=30, complete=55)
    games = [
        game(2025, 1, ANTS, BEES, 90, 80),
        game(2025, 1, CATS, DOGS, 60, 70),
        game(2026, 1, ANTS, BEES, 100, 60),
        game(2026, 1, CATS, DOGS, 70, 70),
        game(2026, 2, ANTS, DOGS, 90, 50),
        game(2026, 2, BEES, CATS, 40, 80),
        live,
        game(2026, 4, ANTS, CATS),
        game(2026, 30, ANTS, BEES, 80, 70, is_final=1),  # finals aren't pages
    ]
    with conn:
        store(conn, games)
    conn.close()
    return path


def read(path):
    return json.loads(path.read_text())


def snapshot(folder):
    return {
        str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()
    }


def test_builds_every_round_with_its_page_and_data(db_path, tmp_path):
    site = tmp_path / "site"
    result = build(db_path, site, now=WHEN)
    assert (result.seasons, result.rounds) == (2, 5)
    assert result.bytes == sum(len(b) for b in snapshot(site).values())
    for year, number in [(2025, 1), (2026, 1), (2026, 2), (2026, 3), (2026, 4)]:
        assert (site / f"{year}/{number}/index.html").is_file()
        assert (site / f"data/rounds/{year}/{number}.json").is_file()
        assert (site / f"data/ladder/{year}/{number}.json").is_file()
    assert not (site / "2026/30").exists()
    assets = (
        "static/app.css",
        "static/app.js",
        "static/favicon.svg",
        "static/apple-touch-icon.png",
        "static/crow.jpg",
    )
    for name in ("index.html", "404.html", *assets, MARKER):
        assert (site / name).is_file()
    assert read(site / "data/build.json") == {
        "built": "2026-12-16T03:54:00+00:00",
        "version": __version__,
        "database": hashlib.sha256(db_path.read_bytes()).hexdigest(),
    }


def test_saved_json_matches_the_live_api(db_path, tmp_path):
    site = tmp_path / "site"
    build(db_path, site, now=WHEN)
    conn = api.open_readonly(db_path)
    try:
        assert read(site / "data/seasons.json") == api.seasons(conn)
        assert read(site / "data/tips.json") == api.tips(conn)
        for year in (2025, 2026):
            assert read(site / f"data/teams/{year}.json") == api.team_results(conn, year)
            assert read(site / f"data/gauntlet/{year}.json") == api.gauntlet_season(conn, year)
        explanations = read(site / "data/engines.json")
        for year, number in [(2025, 1), (2026, 2), (2026, 3), (2026, 4)]:
            live = api.round_detail(conn, year, number)
            assert live.pop("explanations") == explanations
            del live["odds_stale"], live["odds_timing"]  # only saved with odds
            assert read(site / f"data/rounds/{year}/{number}.json") == live
            saved = read(site / f"data/ladder/{year}/{number}.json")
            assert saved == api.ladder_detail(conn, year, number)
    finally:
        conn.close()


def test_a_game_in_play_keeps_its_score_at_build_time(db_path, tmp_path):
    build(db_path, tmp_path / "site", now=WHEN)
    (live,) = read(tmp_path / "site/data/rounds/2026/3.json")["games"]
    assert (live["status"], live["score"]["home"], live["score"]["away"]) == ("live", 40, 30)


def test_pages_read_saved_files_under_the_base_url(db_path, tmp_path):
    build(db_path, tmp_path / "site", "/awful/", now=WHEN)
    for page in ("index.html", "404.html", "2026/2/index.html"):
        html = (tmp_path / "site" / page).read_text()
        assert '<base href="/awful/" />' in html
        assert '<meta name="awful-data" content="static" />' in html
        assert 'content="api"' not in html
        assert "needs JavaScript to show awful's tips" in html
        assert f'src="static/app.js?v={asset_version("app.js")}"' in html
        assert "<code>awful</code>" not in html  # visitors don't have the CLI


@pytest.mark.parametrize(
    ("given", "expected"),
    [("/", "/"), ("", "/"), ("awful", "/awful/"), ("/awful", "/awful/"), ("/a/b-1/", "/a/b-1/")],
)
def test_base_url_is_normalised(given, expected):
    assert normalise_base_url(given) == expected


@pytest.mark.parametrize(
    "given", ["https://example.com/", "/a b/", '/"x/', "/a//b/", "/../", "/./"]
)
def test_base_url_must_be_a_plain_path(given):
    with pytest.raises(StaticError):
        normalise_base_url(given)


@pytest.mark.parametrize("given", ["https://a.goatcounter.com", " https://a.goatcounter.com/ "])
def test_goatcounter_address_is_normalised(given):
    assert normalise_goatcounter(given) == "https://a.goatcounter.com/"


@pytest.mark.parametrize(
    "given", ["awful", "http://a.goatcounter.com/", "https://a.com/count", 'https://a"x/']
)
def test_goatcounter_must_be_a_site_address(given):
    with pytest.raises(StaticError):
        normalise_goatcounter(given)


def test_page_views_are_counted_only_when_asked(db_path, tmp_path):
    for name, options in (("off", []), ("empty", ["--goatcounter", ""])):
        site = tmp_path / name
        result = runner.invoke(app, ["--db", str(db_path), "static", str(site), *options])
        assert result.exit_code == 0, result.output
        assert "goatcounter" not in (site / "index.html").read_text()
    site = tmp_path / "on"
    result = runner.invoke(
        app,
        ["--db", str(db_path), "static", str(site), "--goatcounter", "https://a.goatcounter.com"],
    )
    assert result.exit_code == 0, result.output
    for page in ("index.html", "404.html", "2026/2/index.html"):
        html = (site / page).read_text()
        head = html[: html.index("</head>")]
        assert head.count('data-goatcounter="https://a.goatcounter.com/count"') == 1
        # app.js counts each round, so the script mustn't count the first one as well.
        assert """data-goatcounter-settings='{"no_onload": true}'""" in head
        assert 'integrity="sha384-' in head


def test_the_same_database_gives_the_same_files(db_path, tmp_path):
    build(db_path, tmp_path / "one", now=WHEN)
    later = datetime(2026, 12, 17, tzinfo=UTC)
    build(db_path, tmp_path / "two", now=later)
    one, two = snapshot(tmp_path / "one"), snapshot(tmp_path / "two")
    assert one.keys() == two.keys()
    assert [k for k in one if one[k] != two[k]] == ["data/build.json"]


def test_rebuilding_replaces_an_earlier_build(db_path, tmp_path):
    site = tmp_path / "site"
    build(db_path, site, now=WHEN)
    (site / "stale.json").write_text("{}")
    build(db_path, site, now=WHEN)
    assert not (site / "stale.json").exists()
    assert (site / "index.html").is_file()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["awful.db", "site"]  # no leftovers


def test_builds_into_an_empty_folder(db_path, tmp_path):
    (tmp_path / "site").mkdir()
    build(db_path, tmp_path / "site", now=WHEN)
    assert (tmp_path / "site/index.html").is_file()


def test_leaves_a_folder_it_did_not_make_alone(db_path, tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "notes.txt").write_text("mine")
    with pytest.raises(StaticError, match="wasn't made by awful static"):
        build(db_path, site, now=WHEN)
    assert [p.name for p in site.iterdir()] == ["notes.txt"]


def test_refuses_a_file_the_current_folder_and_the_database_folder(db_path, tmp_path, monkeypatch):
    (tmp_path / "file").write_text("")
    with pytest.raises(StaticError, match="isn't a folder"):
        build(db_path, tmp_path / "file")
    with pytest.raises(StaticError, match="holds the database"):
        build(db_path, tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    with pytest.raises(StaticError, match="current folder"):
        build(db_path, work)


def test_a_failed_build_leaves_the_earlier_one(db_path, tmp_path, monkeypatch):
    site = tmp_path / "site"
    build(db_path, site, now=WHEN)
    before = snapshot(site)

    def broken(*args, **kwargs):
        raise RuntimeError("engine trouble")

    monkeypatch.setattr(api, "ladder_detail", broken)
    with pytest.raises(RuntimeError):
        build(db_path, site, now=WHEN)
    assert snapshot(site) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["awful.db", "site"]


def test_never_changes_the_database(db_path, tmp_path):
    before = db_path.read_bytes()
    build(db_path, tmp_path / "site", now=WHEN)
    assert db_path.read_bytes() == before


def test_an_old_database_gets_a_friendly_error(db_path, tmp_path):
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA user_version = 1")
    conn.close()
    with pytest.raises(StaticError, match="older awful"):
        build(db_path, tmp_path / "site")
    assert not (tmp_path / "site").exists()


def test_static_command_builds_the_site(db_path, tmp_path):
    site = tmp_path / "out"
    result = runner.invoke(app, ["--db", str(db_path), "static", str(site), "--base-url", "awful"])
    assert result.exit_code == 0, result.output
    assert "2 seasons, 5 rounds" in result.output
    assert '<base href="/awful/" />' in (site / "index.html").read_text()


def test_static_command_needs_a_database(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "none.db"), "static", str(tmp_path / "s")])
    assert result.exit_code == 1
    assert "No database" in result.output


def test_static_command_reports_an_unsafe_folder(db_path, tmp_path, monkeypatch):
    (tmp_path / "mine").mkdir()
    (tmp_path / "mine/keep.txt").write_text("")
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["--db", str(db_path), "static", "mine"])
    assert result.exit_code == 1
    assert "mine isn't empty and wasn't made by awful static" in " ".join(result.output.split())


def test_every_page_has_the_copyright_footer(db_path, tmp_path):
    from awful import __version__

    build(db_path, tmp_path / "site", "/", now=datetime(2027, 1, 2, tzinfo=UTC))
    for page in ("index.html", "404.html", "2026/2/index.html"):
        html = (tmp_path / "site" / page).read_text()
        text = re.sub(r"<[^>]+>", "", html)  # the name is a link
        assert f"© Copyright 2027, Michael Davies. Version {__version__}" in text
        assert '<a class="author-link" href="https://michaeldavies.org"' in html
        assert "{{" not in html


def test_every_page_links_home_and_to_github(db_path, tmp_path):
    import re

    build(db_path, tmp_path / "site", "/awful/")
    for page in ("index.html", "404.html", "2026/2/index.html"):
        html = (tmp_path / "site" / page).read_text()
        # The football and the name both go to the base URL, the current round.
        assert '<base href="/awful/" />' in html
        assert len(re.findall(r'<a class="[^"]*brand-home[^"]*" href="\./"', html)) == 2
        footer = html[html.index('<footer class="site-footer">') :]
        assert '<a class="source-link" href="https://github.com/mrda/awful"' in footer
        assert 'class="octocat"' in footer


def test_every_page_has_the_theme_button_and_tooltips(db_path, tmp_path):
    build(db_path, tmp_path / "site", "/awful/")
    for page in ("index.html", "404.html", "2026/2/index.html"):
        html = (tmp_path / "site" / page).read_text()
        # The saved theme is applied in <head>, before the stylesheet paints anything.
        head = html[: html.index("</head>")]
        assert head.index('localStorage.getItem("awful-theme")') < head.index("static/app.css")
        assert 'id="theme-toggle"' in html
        for icon in ("icon-auto", "icon-light", "icon-dark"):
            assert f"theme-icon {icon}" in html
        for button in ("theme-toggle", "menu-open"):
            tag = known(re.search(rf'<button[^>]*id="{button}"[^>]*>', html)).group(0)
            assert "has-tip" in tag and 'data-tip="' in tag
        for item in ("ladder-open", "results-open", "weights-open"):
            tag = known(re.search(rf'<button[^>]*id="{item}"[^>]*>', html)).group(0)
            assert 'role="menuitem"' in tag


def test_the_scoreboard_and_its_font_are_published(db_path, tmp_path):
    build(db_path, tmp_path / "site", "/awful/")
    html = (tmp_path / "site" / "index.html").read_text()
    for part in ('id="round-score"', 'id="round-score-board"', 'id="sb-hour"', 'id="sb-minute"'):
        assert part in html
    font = tmp_path / "site" / "static" / "barlow-condensed-700.woff2"
    assert font.read_bytes()[:4] == b"wOF2"
    licence = (tmp_path / "site" / "static" / "barlow-condensed-OFL.txt").read_text()
    assert "SIL Open Font License" in licence
    css = (tmp_path / "site" / "static" / "app.css").read_text()
    assert 'url("barlow-condensed-700.woff2")' in css


def test_the_handwriting_on_marked_tips_is_published(db_path, tmp_path):
    build(db_path, tmp_path / "site", "/awful/")
    static = tmp_path / "site" / "static"
    assert (static / "caveat-700.woff2").read_bytes()[:4] == b"wOF2"
    assert "SIL Open Font License" in (static / "caveat-OFL.txt").read_text()
    assert 'url("caveat-700.woff2")' in (static / "app.css").read_text()


def test_the_konami_code_has_six_poles_to_raise_its_flags_on(db_path, tmp_path):
    build(db_path, tmp_path / "site", "/awful/")
    html = (tmp_path / "site" / "index.html").read_text()
    posts = known(re.search(r'<div class="sb-posts">(.*?)</div>', html)).group(1)
    assert posts == "<b></b>" * 6
    script = (tmp_path / "site" / "static" / "app.js").read_text()
    css = (tmp_path / "site" / "static" / "app.css").read_text()
    for name in ("sb-flag", "sb-cloth", "has-flags"):
        assert name in script and f".{name}" in css


def test_the_scoreboard_links_to_the_adelaide_oval_in_a_new_tab(db_path, tmp_path):
    build(db_path, tmp_path / "site", "/awful/")
    html = (tmp_path / "site" / "index.html").read_text()
    start = html.index('<p class="sb-info"')
    info = html[start : html.index("</p>", start)]
    words = " ".join(info.split())
    assert "If you want to know more about the Adelaide Oval scoreboard, see" in words
    link = known(
        re.search(r'<a href="https://en.wikipedia.org/wiki/Adelaide_Oval"[^>]*>', info)
    ).group(0)
    assert 'target="_blank"' in link and "noopener" in link


def test_rounds_dont_depend_on_the_day_they_were_built(db_path, tmp_path):
    build(db_path, tmp_path / "site")
    for path in (tmp_path / "site" / "data" / "rounds").rglob("*.json"):
        assert not {"odds_stale", "odds_timing"} & read(path).keys()


def test_the_font_is_asked_for_by_one_address(db_path, tmp_path):
    build(db_path, tmp_path / "site")
    html = (tmp_path / "site" / "index.html").read_text()
    css = (tmp_path / "site" / "static" / "app.css").read_text()
    assert 'href="static/barlow-condensed-700.woff2"' in html
    assert 'url("barlow-condensed-700.woff2")' in css
