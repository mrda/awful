# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Posting to Bluesky (SPEC R57), through its public AT Protocol API."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx

from awful import __version__

if TYPE_CHECKING:
    from awful.social import Account, Post

BASE_URL = "https://bsky.social/xrpc/"
LIMIT = 300  # characters in a post
PICTURE_LIMIT = 1_000_000  # bytes in a picture
TIMEOUT = 20.0


def record(post: Post, blob: Any, now: datetime) -> dict[str, Any]:
    """The post as Bluesky stores it, with its uploaded picture `blob`.

    Links are given as UTF-8 byte positions.
    """
    before, found, _ = post.text.rpartition(post.link_text)
    assert found, "the link's text is part of the post"
    start = len(before.encode())
    return {
        "$type": "app.bsky.feed.post",
        "text": post.text,
        "createdAt": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "langs": ["en"],
        "facets": [
            {
                "index": {"byteStart": start, "byteEnd": start + len(post.link_text.encode())},
                "features": [{"$type": "app.bsky.richtext.facet#link", "uri": post.link_url}],
            }
        ],
        "embed": {
            "$type": "app.bsky.embed.images",
            "images": [
                {
                    "image": blob,
                    "alt": post.picture.description,
                    "aspectRatio": {"width": post.picture.width, "height": post.picture.height},
                }
            ],
        },
    }


def send(account: Account, post: Post, *, transport: httpx.BaseTransport | None = None) -> str:
    """Sign in, upload the picture, post, and return the post's web address."""
    from awful.social import SocialError

    if len(post.picture.png) > PICTURE_LIMIT:
        raise SocialError("The picture is too big for Bluesky.", "Nothing was posted.")
    # Not config.user_agent(): that has the reader's email address, which is for Squiggle.
    headers = {"User-Agent": f"awful/{__version__}"}
    with httpx.Client(
        base_url=BASE_URL, headers=headers, timeout=TIMEOUT, transport=transport
    ) as http:
        try:
            session = _call(
                http,
                "com.atproto.server.createSession",
                {"identifier": account.username, "password": account.password},
            )
            token, did, handle = session["accessJwt"], session["did"], session["handle"]
            uploaded = _call(http, "com.atproto.repo.uploadBlob", post.picture.png, token)
            blob = uploaded["blob"]
        except httpx.HTTPError as exc:
            raise SocialError("Couldn't reach Bluesky.", "Nothing was posted.") from exc
        except (KeyError, TypeError, ValueError) as exc:
            raise SocialError("Bluesky's answer made no sense.", "Nothing was posted.") from exc
        try:
            created = _call(
                http,
                "com.atproto.repo.createRecord",
                {
                    "repo": did,
                    "collection": "app.bsky.feed.post",
                    "record": record(post, blob, datetime.now(UTC)),
                },
                token,
            )
            key = created["uri"].rpartition("/")[2]
        except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError) as exc:
            # It may have arrived and only the answer been lost.
            raise SocialError(
                "Lost contact with Bluesky while posting.",
                "It may have been posted: check the account before trying again.",
            ) from exc
    return f"https://bsky.app/profile/{handle}/post/{key}"


def _call(
    http: httpx.Client, method: str, body: dict[str, Any] | bytes, token: str = ""
) -> dict[str, Any]:
    """Call an API method with JSON, or a PNG's bytes, turning refusals into a SocialError."""
    from awful.social import SocialError

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if isinstance(body, bytes):
        response = http.post(method, content=body, headers={**headers, "Content-Type": "image/png"})
    else:
        response = http.post(method, json=body, headers=headers)
    if response.is_success:
        return response.json()
    try:
        problem = response.json()
        error, message = str(problem.get("error", "")), str(problem.get("message", ""))
    except ValueError, AttributeError:
        error = message = ""
    if error == "AuthFactorTokenRequired":
        raise SocialError(
            "Bluesky wants an emailed sign-in code for this account.",
            "Use an app password instead: Bluesky's Settings → Privacy and security → "
            "App passwords.",
        )
    if response.status_code == 401 and not token:
        raise SocialError(
            "Bluesky didn't accept the username and password.",
            "Check the bluesky entry in socials.yaml.",
        )
    if response.status_code == 429:
        raise SocialError("Bluesky says awful has tried too often.", "Wait a while, then retry.")
    if response.status_code >= 500:  # it may have been done before the error
        raise httpx.HTTPStatusError("server error", request=response.request, response=response)
    detail = f": {message or error}" if message or error else ""
    raise SocialError(
        f"Bluesky refused (HTTP {response.status_code}){detail}", "Nothing was posted."
    )
