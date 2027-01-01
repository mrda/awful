# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Sharing awful's tips on social media (SPEC R57).

This module builds the post and reads the account details; each platform has a module of
its own that sends it. To add one, write its module and list it in PLATFORMS.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from awful import config
from awful.roundinfo import RoundInfo, TeamInfo, display_name

SITE_URL = "https://awful.michaeldavies.org/"
SITE_LABEL = "awful.michaeldavies.org"  # as shown in the post, linked to SITE_URL
CREDENTIALS_FILE = "socials.yaml"


class SocialError(Exception):
    """A post couldn't be built or sent. The message is safe to show: no passwords.
    `hint` says what to do about it."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


# --- the post -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Outcome:
    """How a game went, beside awful's tip for it."""

    winner: TeamInfo | None  # None for a draw
    margin: int
    correct: bool  # a draw counts as correct, as everywhere in awful


@dataclass(frozen=True, slots=True)
class TippedGame:
    home: TeamInfo
    away: TeamInfo
    winner: TeamInfo
    margin: int  # in points, at least 1
    outcome: Outcome | None = None  # once it's played

    @property
    def spot_on(self) -> bool:
        """The right winner by exactly the right margin."""
        result = self.outcome
        return result is not None and result.winner == self.winner and result.margin == self.margin

    @property
    def correction(self) -> str:
        """What the marker writes beside the tipped margin: "20", or "GEE 20" if the other
        team won. The tick, cross or "draw" says the rest."""
        result = self.outcome
        assert result is not None, "only a played game is marked"
        if self.spot_on:
            return "spot on!"
        if result.correct or result.winner is None:
            return str(result.margin)
        return f"{result.winner.abbrev} {result.margin}"


@dataclass(frozen=True, slots=True)
class Picture:
    png: bytes = field(repr=False)
    width: int
    height: int
    description: str  # what it shows, for people who can't see it


@dataclass(frozen=True, slots=True)
class Post:
    text: str
    link_text: str  # the part of `text` that links to `link_url`
    link_url: str
    picture: Picture


def tipped_games(info: RoundInfo) -> list[TippedGame]:
    """The consensus's tip for each game of a round."""
    return [
        TippedGame(
            game.home,
            game.away,
            tip.winner,
            max(1, round(tip.margin or 0)),
            None if tip.correct is None else Outcome(game.winner, game.margin, tip.correct),
        )
        for game in info.games
        if game.home and game.away and (tip := game.consensus) and tip.winner
    ]


def _in_words(game: TippedGame) -> str:
    loser = game.away if game.winner == game.home else game.home
    return (
        f"{display_name(game.winner.name)} to beat {display_name(loser.name)} "
        f"by {_points(game.margin)}."
    )


def _points(margin: int) -> str:
    return f"{margin} point{'s' if margin != 1 else ''}"


def _marked_in_words(game: TippedGame) -> str:
    result = game.outcome
    assert result is not None, "only a played game is marked"
    if result.winner is None:
        how = "It was a draw, which counts as right."
    else:
        verdict = "Spot on" if game.spot_on else "Right" if result.correct else "Wrong"
        how = f"{verdict}: {display_name(result.winner.name)} won by {_points(result.margin)}."
    return f"{_in_words(game)} {how}"


def predictions_post(info: RoundInfo) -> Post:
    """A short post with a picture card of awful's tip for every game of a round."""
    from awful.social.card import draw_card  # loads the drawing library only when needed

    games = tipped_games(info)
    title = f"{info.name}, {info.year}"
    if not games:
        raise SocialError(f"awful has no tips for {title}.")
    png, width, height = draw_card(title, games)
    description = "\n".join(
        [f"Awful's footy tip predictions for {title}.", *(_in_words(g) for g in games)]
    )
    return Post(
        f"🏉 Footy Tip Predictions for {title}\n\nBrought to you by Awful {SITE_LABEL}",
        SITE_LABEL,
        SITE_URL,
        Picture(png, width, height, description),
    )


def score_post(info: RoundInfo) -> tuple[Post, list[TippedGame]]:
    """A post marking awful's tips against the results, and the games it marks: those of
    the round that have been played."""
    from awful.social.card import draw_card

    games = [game for game in tipped_games(info) if game.outcome]
    title = f"{info.name}, {info.year}"
    if not games:
        raise SocialError(
            f"No results to mark for {title} yet.",
            "If it has been played, awful update fetches the results.",
        )
    so_far = " so far" if info.played < info.total else ""
    right = sum(game.outcome.correct for game in games if game.outcome)
    score = f"awful got {right} of {len(games)} right{so_far}"
    png, width, height = draw_card(title + so_far, games, marked=True)
    description = "\n".join(
        [f"Awful's footy tips for {title}, marked: {score}.", *(_marked_in_words(g) for g in games)]
    )
    post = Post(
        f"🏉 Footy Tip Results for {title}\n\n{score}\n\nBrought to you by Awful {SITE_LABEL}",
        SITE_LABEL,
        SITE_URL,
        Picture(png, width, height, description),
    )
    return post, games


# --- accounts -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Account:
    username: str
    password: str = field(repr=False)


def _example(platform: str) -> str:
    return f"{platform}:\n  username: your-account\n  password: your-password"


def credentials_path() -> Path:
    """socials.yaml in the current folder, like awful's other private files."""
    return config.user_file_folder() / CREDENTIALS_FILE


def account(platform: str) -> Account:
    """The account for `platform` in socials.yaml."""
    try:
        text = credentials_path().read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SocialError(
            f"No {CREDENTIALS_FILE} in this folder.",
            f"Create it with your account:\n{_example(platform)}",
        ) from None
    except OSError, UnicodeDecodeError:
        raise SocialError(f"Couldn't read {CREDENTIALS_FILE}.") from None
    try:
        # BaseLoader keeps every value as text, so a password of 0123 stays as typed.
        data = yaml.load(text, Loader=yaml.BaseLoader)
    except yaml.YAMLError as exc:
        # Only say where: the error itself can quote the password.
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark else ""
        raise SocialError(
            f"{CREDENTIALS_FILE} isn't valid YAML{where}.",
            "Put the password in 'single quotes' if it has symbols in it.",
        ) from None
    entry = data.get(platform) if isinstance(data, dict) else None
    values = {}
    for name in ("username", "password"):
        value = entry.get(name) if isinstance(entry, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise SocialError(
                f"No {platform} {name} in {CREDENTIALS_FILE}.",
                f"It should look like this:\n{_example(platform)}",
            )
        values[name] = value.strip()
    return Account(values["username"].removeprefix("@"), values["password"])


# --- platforms ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Platform:
    label: str  # its name, as shown
    send: Callable[[Account, Post], str]  # posts, and returns the post's web address


def _platforms() -> dict[str, Platform]:
    from awful.social import bluesky

    return {"bluesky": Platform("Bluesky", bluesky.send)}


PLATFORMS = _platforms()
DEFAULT_PLATFORM = "bluesky"  # the one `awful social predict` suggests
