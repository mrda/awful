# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Sharing tips on social media (SPEC R57). Bluesky is faked: nothing is ever posted."""

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from builders import ANTS, BEES, CATS, DOGS, game, store
from PIL import Image
from typer.testing import CliRunner

from awful import config, db, social
from awful.cli import app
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
)

runner = CliRunner()
PASSWORD = "sw0rdfish: #1"
PICTURE = Picture(b"a png", 1200, 1346, "Sydney to beat Geelong.")
POST = Post(
    "Tips – café\n\nBy Awful mrda.github.io/awful", social.SITE_LABEL, social.SITE_URL, PICTURE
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
        "🏉 Footy Tip Predictions for Round 1, 2027\n\nBrought to you by Awful mrda.github.io/awful"
    )
    assert len(post.text) <= bluesky.LIMIT
    assert post.link_url == "https://mrda.github.io/awful/"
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
    assert linked == b"mrda.github.io/awful"
    assert made["facets"][0]["features"][0]["uri"] == "https://mrda.github.io/awful/"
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
    result = run("post", "Bluesky", run.year + 1, 1)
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
    result = run("post", "bluesky", run.year + 1, 1)
    assert result.exit_code == 1 and "No socials.yaml" in result.output
    (folder / "socials.yaml").write_text("bluesky:\n  username: me\n  password: secret\n")
    result = run("post", "bluesky", run.year - 1, 1)
    assert result.exit_code == 1 and "has started" in result.output
    result = run("post", "myspace", run.year + 1, 1)
    assert result.exit_code == 1 and "can't post to 'myspace'" in result.output
    assert run("post", "bluesky").exit_code == 2  # no round
    assert run.sent == []
    assert "won't post it" in run("predict", run.year - 1, 1).output
