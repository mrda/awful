# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Sharing tips on social media (SPEC R57). Bluesky is faked: nothing is ever posted."""

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO, StringIO
from pathlib import Path

import httpx
import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store
from PIL import Image
from rich.console import Console
from typer.testing import CliRunner

from awful import config, db, social
from awful.cli import app
from awful.render import post_view
from awful.roundinfo import RoundInfo, TeamInfo, Tip, round_info
from awful.rounds import Round, season_year
from awful.social import (
    Account,
    Picture,
    Platform,
    Post,
    SocialError,
    account,
    bluesky,
    predictions_post,
    score_post,
)

runner = CliRunner()
PASSWORD = "sw0rdfish: #1"
PICTURE = Picture(b"a png", 1200, 1346, "Sydney to beat Geelong.")
POST = Post(
    "Tips – café\n\nBy Awful awful.michaeldavies.org", social.SITE_LABEL, social.SITE_URL, PICTURE
)
ME = Account("tips.bsky.social", PASSWORD)


# --- the post -------------------------------------------------------------------------


def info(*tips: tuple[str, str, str, float]) -> RoundInfo:
    """A round of (home, away, winner, margin) tips; teams abbreviate to three letters."""
    empty = round_info(Round(2027, 1, "Round 1", []), {}, None, None, None)
    base = game(2027, 1, ANTS, BEES)
    rows = round_info(Round(2027, 1, "Round 1", [base]), {}, None, None, None).games

    def team(name: str) -> TeamInfo:
        return TeamInfo(1, name, name[:3].upper())

    return replace(
        empty,
        games=[
            replace(rows[0], home=team(h), away=team(a), consensus=Tip(team(w), m, None))
            for h, a, w, m in tips
        ],
    )


def test_post_has_the_heading_link_and_picture():
    post = predictions_post(
        info(("Sydney", "Geelong", "Sydney", 11.4), ("Carlton", "Essendon", "Essendon", 0.2))
    )
    assert post.text == (
        "🏉 Footy Tip Predictions for Round 1, 2027\n\n"
        "Brought to you by Awful awful.michaeldavies.org"
    )
    assert len(post.text) <= bluesky.LIMIT
    assert post.link_url == "https://awful.michaeldavies.org/"
    assert post.picture.description == (
        "Awful's footy tip predictions for Round 1, 2027.\n"
        "Sydney to beat Geelong by 11 points.\n"
        "Essendon to beat Carlton by 1 point."
    )


@pytest.mark.parametrize("count", [1, 9])
def test_picture_grows_with_the_round_and_fits_bluesky(count):
    tips = [("Western Bulldogs", "North Melbourne", "Western Bulldogs", 199)] * count
    picture = predictions_post(info(*tips)).picture
    with Image.open(BytesIO(picture.png)) as image:
        assert image.format == "PNG"
        assert image.size == (picture.width, picture.height) == (1200, 356 + 110 * count)
    assert len(picture.png) < bluesky.PICTURE_LIMIT


def test_picture_shows_the_winners_badge_brighter():
    def badge(winner: str, x: int) -> tuple[int, ...]:
        picture = predictions_post(info(("Sydney", "Geelong", winner, 5))).picture
        with Image.open(BytesIO(picture.png)) as image:
            pixel = image.convert("RGB").getpixel((x, 320))
        assert isinstance(pixel, tuple)
        return pixel

    red = 84  # in the first stripe of the home team's badge
    assert badge("Sydney", red) == (0xED, 0x17, 0x1F)
    assert badge("Geelong", red)[0] < 0xED


def test_football_is_a_render_of_the_current_svg():
    svg = Path(social.__file__).parent.parent / "web" / "static" / "favicon.svg"
    assert hashlib.sha256(svg.read_bytes()).hexdigest() == (
        "56a3c07d07f2b0353af7dfd6e2c7d635e98abcf72e950360e2997d4d975751c2"
    ), "favicon.svg changed: render it again as social/football.png (600 x 600, transparent)"


SYD, GEE = TeamInfo(1, "Sydney", "SYD"), TeamInfo(2, "Geelong", "GEE")


def marked(*results: tuple[TeamInfo | None, int, bool | None], total: int = 0) -> RoundInfo:
    """A round tipping Sydney to beat Geelong by 11 each time, with (winner, margin, right?)
    results; None for right? is a game still to be played."""
    base = info(*[("Sydney", "Geelong", "Sydney", 11)] * len(results))
    games = [
        replace(
            row, home=SYD, away=GEE, winner=winner, margin=margin, consensus=Tip(SYD, 11, right)
        )
        for row, (winner, margin, right) in zip(base.games, results, strict=True)
    ]
    played = sum(right is not None for *_, right in results)
    return replace(base, games=games, played=played, total=total or len(games))


def test_score_post_marks_every_kind_of_result():
    post, games = score_post(
        marked((SYD, 20, True), (GEE, 1, False), (None, 0, True), (SYD, 11, True), (GEE, 11, False))
    )
    assert [g.correction for g in games] == ["20", "GEE 1", "0", "spot on!", "GEE 11"]
    assert post.text == (
        "🏉 Footy Tip Results for Round 1, 2027\n\nawful got 3 of 5 right\n\n"
        "Brought to you by Awful awful.michaeldavies.org"
    )
    tip = "Sydney to beat Geelong by 11 points."
    assert post.picture.description.splitlines() == [
        "Awful's footy tips for Round 1, 2027, marked: awful got 3 of 5 right.",
        f"{tip} Right: Sydney won by 20 points.",
        f"{tip} Wrong: Geelong won by 1 point.",
        f"{tip} It was a draw, which counts as right.",
        f"{tip} Spot on: Sydney won by 11 points.",
        f"{tip} Wrong: Geelong won by 11 points.",
    ]
    assert len(post.picture.png) < bluesky.PICTURE_LIMIT


def test_score_post_marks_only_played_games():
    post, games = score_post(marked((SYD, 20, True), (None, 0, None)))
    assert len(games) == 1
    assert "awful got 1 of 1 right so far" in post.text
    assert post.picture.height == 356 + 110


def test_score_post_needs_a_result():
    with pytest.raises(SocialError, match="No results to mark"):
        score_post(marked((None, 0, None)))


def test_marked_picture_is_green_for_right_and_red_for_wrong():
    def margin_colours(result) -> set:
        picture = score_post(marked(result))[0].picture
        with Image.open(BytesIO(picture.png)) as image:
            strip = image.convert("RGB").crop((1060, 270, 1160, 370))  # where the tick goes
        colours = strip.getcolors(100_000)
        assert colours is not None
        return {colour for _, colour in colours}

    green, red = (0x6F, 0xE3, 0x9B), (0xFF, 0x6B, 0x5E)
    right, wrong = margin_colours((SYD, 20, True)), margin_colours((GEE, 5, False))
    assert green in right and red not in right
    assert red in wrong and green not in wrong
    drawn = margin_colours((None, 0, True))
    assert green in drawn and red not in drawn


def test_a_draw_says_draw_instead_of_a_tick():
    post, games = score_post(marked((None, 0, True)))
    console = Console(width=80, record=True, file=StringIO())
    console.print(post_view(post, games))
    text = console.export_text()
    assert "draw  SYD v GEE  Sydney by 11 → 0" in text and "✓" not in text
    assert "awful got 1 of 1 right" in text


def test_no_tips_is_an_error():
    with pytest.raises(SocialError, match="no tips"):
        predictions_post(info())


# --- socials.yaml ---------------------------------------------------------------------


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "user_file_folder", lambda: tmp_path)
    return tmp_path


def test_account(folder):
    (folder / "socials.yaml").write_text(
        "bluesky:\n  username: '@tips.bsky.social'\n  password: 0123\n"
    )
    found = account("bluesky")
    assert (found.username, found.password) == ("tips.bsky.social", "0123")
    assert "0123" not in repr(found)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (None, "No socials.yaml"),
        ("", "No bluesky username"),
        ("just words", "No bluesky username"),
        ("x:\n  username: me\n  password: secret\n", "No bluesky username"),
        ("bluesky:\n  username: me\n  password:\n", "No bluesky password"),
        ("bluesky:\n  username: me\n  password: 'secret\n", "isn't valid YAML"),
        ("bluesky:\n  username: me\n  password: secret: x\n", "isn't valid YAML"),
    ],
)
def test_account_problems_never_show_the_password(folder, text, message):
    if text is not None:
        (folder / "socials.yaml").write_text(text)
    with pytest.raises(SocialError, match=message) as caught:
        account("bluesky")
    assert "secret" not in str(caught.value) + caught.value.hint


def test_git_ignores_the_accounts_file():
    ignored = (Path(__file__).parent.parent / ".gitignore").read_text().splitlines()
    assert "socials.yaml" in ignored


# --- Bluesky --------------------------------------------------------------------------


SESSION = {
    "accessJwt": "token",
    "refreshJwt": "r",
    "did": "did:plc:x",
    "handle": "tips.bsky.social",
}
CREATED = {"uri": "at://did:plc:x/app.bsky.feed.post/3kabc", "cid": "c"}


BLOB = {"$type": "blob", "ref": {"$link": "bafy"}, "mimeType": "image/png", "size": 5}


def fake(session=(200, SESSION), uploaded=(200, {"blob": BLOB}), created=(200, CREATED)):
    """A stand-in Bluesky and the requests it gets. An exception is raised, not answered."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        method = request.url.path.rpartition(".")[2]
        answer = {"createSession": session, "uploadBlob": uploaded, "createRecord": created}[method]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer[0], json=answer[1])

    return httpx.MockTransport(handler), requests


def test_send(monkeypatch):
    monkeypatch.setenv("AWFUL_USER", "reader@example.com")
    transport, requests = fake()
    url = bluesky.send(ME, POST, transport=transport)
    assert url == "https://bsky.app/profile/tips.bsky.social/post/3kabc"
    login, upload, create = requests
    assert upload.content == b"a png" and upload.headers["Content-Type"] == "image/png"
    assert upload.headers["Authorization"] == "Bearer token"
    assert str(login.url) == "https://bsky.social/xrpc/com.atproto.server.createSession"
    assert json.loads(login.content) == {"identifier": ME.username, "password": PASSWORD}
    assert create.headers["Authorization"] == "Bearer token"
    body = json.loads(create.content)
    assert (body["repo"], body["collection"]) == ("did:plc:x", "app.bsky.feed.post")
    assert body["record"]["text"] == POST.text
    [picture] = body["record"]["embed"]["images"]
    assert picture["image"] == BLOB and picture["alt"] == PICTURE.description
    assert picture["aspectRatio"] == {"width": 1200, "height": 1346}
    for request in requests:  # the reader's email address is only for Squiggle
        assert "reader@example.com" not in str(request.headers) + request.content.decode()


def test_link_positions_are_utf8_bytes():
    made = bluesky.record(POST, BLOB, datetime(2027, 3, 16, tzinfo=UTC))
    index = made["facets"][0]["index"]
    linked = POST.text.encode()[index["byteStart"] : index["byteEnd"]]
    assert linked == b"awful.michaeldavies.org"
    assert made["facets"][0]["features"][0]["uri"] == "https://awful.michaeldavies.org/"
    assert made["createdAt"] == "2027-03-16T00:00:00.000Z"


@pytest.mark.parametrize(
    ("answers", "message", "hint"),
    [
        ({"session": (401, {"error": "AuthenticationRequired"})}, "didn't accept", "socials.yaml"),
        ({"session": (401, {"error": "AuthFactorTokenRequired"})}, "sign-in code", "app password"),
        ({"session": (429, {})}, "too often", "Wait"),
        ({"session": httpx.ConnectError("no")}, "Couldn't reach", "Nothing was posted"),
        ({"session": (200, {})}, "made no sense", "Nothing was posted"),
        ({"session": (502, {})}, "Couldn't reach", "Nothing was posted"),
        ({"uploaded": httpx.ReadTimeout("slow")}, "Couldn't reach", "Nothing was posted"),
        ({"uploaded": (400, {"message": "Bad blob"})}, "Bad blob", "Nothing was posted"),
        ({"uploaded": (200, {})}, "made no sense", "Nothing was posted"),
        ({"created": (400, {"message": "Too long"})}, "Too long", "Nothing was posted"),
        ({"created": httpx.ReadTimeout("slow")}, "Lost contact", "may have been posted"),
        ({"created": (502, {})}, "Lost contact", "may have been posted"),
    ],
)
def test_send_problems(answers, message, hint):
    transport, _ = fake(**answers)
    with pytest.raises(SocialError, match=message) as caught:
        bluesky.send(ME, POST, transport=transport)
    assert hint in caught.value.hint
    assert PASSWORD not in str(caught.value) + caught.value.hint


def test_send_refuses_a_picture_over_the_limit():
    transport, requests = fake()
    big = replace(POST, picture=replace(PICTURE, png=b"x" * (bluesky.PICTURE_LIMIT + 1)))
    with pytest.raises(SocialError, match="too big"):
        bluesky.send(ME, big, transport=transport)
    assert requests == []


# --- the commands ---------------------------------------------------------------------


@pytest.fixture
def run(folder, monkeypatch):
    """Runs awful with a round 1 last year (played) and next year (to come). `run.sent`
    is what would have been posted."""
    year = season_year()
    connection = db.connect(folder / "awful.db")
    with connection:
        store(
            connection,
            [
                game(year - 1, 1, ANTS, BEES, 90, 80),
                game(year + 1, 1, ANTS, BEES),
                game(year + 1, 1, CATS, DOGS, day=1),
            ],
        )
    connection.close()
    monkeypatch.chdir(folder)  # where the picture is saved
    sent: list[tuple[Account, Post]] = []

    def send(who: Account, post: Post) -> str:
        sent.append((who, post))
        return "https://bsky.app/profile/me/post/1"

    monkeypatch.setitem(social.PLATFORMS, "bluesky", Platform("Bluesky", send))

    def go(*args):
        return runner.invoke(
            app,
            ["--db", str(folder / "awful.db"), "social", *map(str, args)],
            env={"COLUMNS": "100"},
        )

    go.sent = sent  # pyright: ignore[reportFunctionMemberAccess]
    go.year = year  # pyright: ignore[reportFunctionMemberAccess]
    return go


def test_predict_shows_the_post_and_sends_nothing(run, folder):
    result = run("predict", run.year + 1, 1)
    assert result.exit_code == 0, result.output
    assert f"Footy Tip Predictions for Round 1, {run.year + 1}" in result.output
    assert result.output.count(" to beat ") == 2 and "Not posted" in result.output
    name = f"awful-{run.year + 1}-round-1.png"
    assert name in result.output
    assert (folder / name).read_bytes().startswith(b"\x89PNG")
    assert run.sent == []


def test_post_sends_what_predict_shows(run, folder):
    (folder / "socials.yaml").write_text("bluesky:\n  username: me\n  password: secret\n")
    result = run("predict", run.year + 1, 1, "--post", "Bluesky")
    assert result.exit_code == 0, result.output
    assert "Posted to Bluesky as me" in result.output and "/post/1" in result.output
    assert "secret" not in result.output
    [(who, post)] = run.sent
    assert who.password == "secret"
    shown = run("predict", run.year + 1, 1).output
    lines = post.text.splitlines() + post.picture.description.splitlines()
    assert all(line in shown for line in lines)
    assert (folder / f"awful-{run.year + 1}-round-1.png").read_bytes() == post.picture.png


def test_post_refusals(run, folder):
    result = run("predict", run.year + 1, 1, "--post", "bluesky")
    assert result.exit_code == 1 and "No socials.yaml" in result.output
    (folder / "socials.yaml").write_text("bluesky:\n  username: me\n  password: secret\n")
    result = run("predict", run.year - 1, 1, "--post", "bluesky")
    assert result.exit_code == 1 and "has started" in result.output
    result = run("predict", run.year + 1, 1, "--post", "myspace")
    assert result.exit_code == 1 and "can't post to 'myspace'" in result.output
    assert run("predict", "--post", "bluesky").exit_code == 2  # no round
    assert run.sent == []
    assert "needs --force" in run("predict", run.year - 1, 1).output


def test_force_posts_predictions_for_a_round_that_has_started(run, folder):
    (folder / "socials.yaml").write_text("bluesky:\n  username: me\n  password: secret\n")
    result = run("predict", run.year - 1, 1, "--force")
    assert result.exit_code == 0 and "Not posted" in result.output  # still only a preview
    assert run.sent == []
    result = run("predict", run.year - 1, 1, "--post", "bluesky", "--force")
    assert result.exit_code == 0, result.output
    assert "Posted to Bluesky" in result.output
    assert len(run.sent) == 1


def test_score_shows_the_marked_tips_and_sends_nothing(run, folder):
    result = run("score", run.year - 1, 1)
    assert result.exit_code == 0, result.output
    assert f"Footy Tip Results for Round 1, {run.year - 1}" in result.output
    assert "awful got " in result.output and " of 1 right" in result.output
    assert "ANT v BEE" in result.output and "Not posted" in result.output
    assert ("✓" if "got 1 of 1" in result.output else "✗") in result.output
    assert (folder / f"awful-{run.year - 1}-round-1-results.png").exists()
    result = run("score", run.year + 1, 1)
    assert result.exit_code == 1 and "No results to mark" in result.output
    assert run.sent == []


def test_post_score_sends_what_score_shows(run, folder):
    (folder / "socials.yaml").write_text("bluesky:\n  username: me\n  password: secret\n")
    result = run("score", run.year + 1, 1, "--post", "bluesky")
    assert result.exit_code == 1 and "No results to mark" in result.output and run.sent == []
    assert f"awful social score {run.year - 1} 1 --post bluesky" in " ".join(
        run("predict", run.year - 1, 1, "--post", "bluesky").output.split()
    )
    result = run("score", run.year - 1, 1, "--post", "bluesky")
    assert result.exit_code == 0, result.output
    [(_, post)] = run.sent
    assert "Footy Tip Results" in post.text
    run("score", run.year - 1, 1)
    saved = folder / f"awful-{run.year - 1}-round-1-results.png"
    assert saved.read_bytes() == post.picture.png
