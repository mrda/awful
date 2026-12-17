# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Client for API-Sports' AFL API (https://api-sports.io/documentation/afl/v1), a
backup data source (SPEC R43).

Its data is shaped differently from Squiggle's, and less tidily, so this module maps it
onto what awful stores:

- **Teams** become Squiggle's team ids and names ("Geelong Cats" is Geelong, id 7).
- **Grounds** become awful's canonical names ("Melbourne Cricket Ground" is "M.C.G.").
- **Games** get ids well clear of Squiggle's, so the two can never collide.
- **Rounds:** home-and-away rounds keep API-Sports' week number (0 is the Opening
  Round). Its round labels for finals are unreliable (missing in 2022, "Regular Season"
  in 2023, two spellings in 2024), so finals are found from the labels when there are
  any, and otherwise, in a finished season, as its last nine games. They're numbered on
  from the last home-and-away round as Squiggle does: Finals Week 1 (4 games),
  Semi-Finals (2), Preliminary Finals (2) and the Grand Final.
- **Kickoff times:** API-Sports labels times UTC, but for some seasons (2022 and 2023)
  they are really Melbourne clock time. AFL games start between about 11am and 8pm in
  Melbourne, which is 1am to 10am UTC, so a season whose "UTC" times mostly fall between
  10am and 10pm is read as Melbourne time.
- **Cancelled games** are left out. API-Sports' 2024 season, for example, lists 72
  cancelled copies of games that were played on other days.

Requests need an API key, from the APISPORTS_KEY environment variable.
"""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Self

import httpx

from awful import __version__
from awful.config import MELBOURNE
from awful.sources import SeasonUnavailable, SourceError
from awful.squiggle import Game, Team
from awful.venues import canonical

BASE_URL = "https://v1.afl.api-sports.io/"
DEFAULT_TIMEOUT = 20.0
# The environment variable holding the key. APISPORTS-KEY (with a hyphen) is also read,
# though most shells can't set a name with a hyphen in it.
KEY_ENV_VARS = ("APISPORTS_KEY", "APISPORTS-KEY")
# API-Sports' id for the AFL Premiership.
AFL_LEAGUE = 1
# Added to API-Sports game ids so they never clash with Squiggle's.
GAME_ID_OFFSET = 10_000_000
# Teams API-Sports has that Squiggle doesn't (a new club) get ids from here up.
TEAM_ID_OFFSET = 1_000

# API-Sports club name -> Squiggle (id, name, abbreviation, debut year).
CLUBS: dict[str, tuple[int, str, str, int]] = {
    "Adelaide Crows": (1, "Adelaide", "ADE", 1991),
    "Brisbane Lions": (2, "Brisbane Lions", "BRI", 1987),
    "Carlton Blues": (3, "Carlton", "CAR", 1897),
    "Collingwood Magpies": (4, "Collingwood", "COL", 1897),
    "Essendon Bombers": (5, "Essendon", "ESS", 1897),
    "Fremantle Dockers": (6, "Fremantle", "FRE", 1995),
    "Geelong Cats": (7, "Geelong", "GEE", 1897),
    "Gold Coast Suns": (8, "Gold Coast", "GCS", 2011),
    "Greater Western Sydney Giants": (9, "Greater Western Sydney", "GWS", 2012),
    "Hawthorn Hawks": (10, "Hawthorn", "HAW", 1925),
    "Melbourne Demons": (11, "Melbourne", "MEL", 1897),
    "North Melbourne Kangaroos": (12, "North Melbourne", "NOR", 1925),
    "Port Adelaide Power": (13, "Port Adelaide", "POR", 1997),
    "Richmond Tigers": (14, "Richmond", "RIC", 1908),
    "St Kilda Saints": (15, "St Kilda", "STK", 1897),
    "Sydney Swans": (16, "Sydney", "SYD", 1897),
    "West Coast Eagles": (17, "West Coast", "WCE", 1987),
    "Western Bulldogs": (18, "Western Bulldogs", "WBD", 1925),
}

# API-Sports ground name -> awful's name (before awful.venues.canonical).
VENUES: dict[str, str] = {
    "Melbourne Cricket Ground": "M.C.G.",
    "Sydney Cricket Ground": "S.C.G.",
    "People First Stadium": "Carrara",
    "Heritage Bank Stadium": "Carrara",
    "Metricon Stadium": "Carrara",
    "Engie Stadium": "Sydney Showground",
    "GIANTS Stadium": "Sydney Showground",
    "Blundstone Arena": "Bellerive Oval",
    "Ninja Stadium": "Bellerive Oval",
    "UTAS Stadium": "York Park",
    "TIO Stadium": "Marrara Oval",
    "TIO Traeger Park": "Traeger Park",
    "Cazalys Stadium": "Cazaly's Stadium",
    "Barossa Oval": "Barossa Park",
}

# Game statuses (short codes). Unknown codes are treated as a game in progress.
FINISHED = {"FT", "AOT", "AET"}
NOT_STARTED = {"NS", "TBD", "PST"}
LEFT_OUT = {"CANC", "ABD", "AWD", "WO", "SUSP", "INT"}
# How far through a game each in-play status is, as a percentage (Squiggle's "complete").
IN_PLAY = {"Q1": 12, "Q2": 37, "HT": 50, "Q3": 62, "QT": 75, "BT": 75, "Q4": 87, "OT": 95}

# Finals weeks: (games, round name, Squiggle's is_final code). In week 1, Squiggle marks
# the two qualifying finals (top-four teams) 3 and the two elimination finals 2.
QUALIFYING_FINAL = 3
FINALS = (
    (4, "Finals Week 1", 2),
    (2, "Semi-Finals", 4),
    (2, "Preliminary Finals", 5),
    (1, "Grand Final", 6),
)
FINALS_GAMES = sum(count for count, _, _ in FINALS)


class ApiSportsError(SourceError):
    """API-Sports could not be reached, refused the request, or returned something
    unusable."""


def api_key() -> str | None:
    """The API key from the environment, if set."""
    for name in KEY_ENV_VARS:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


class ApiSportsClient:
    """API-Sports' AFL API, answering in awful's terms. Use as a context manager."""

    name = "API-Sports"

    def __init__(
        self,
        key: str | None = None,
        base_url: str = BASE_URL,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        key = key or api_key()
        if not key:
            raise ApiSportsError(
                "API-Sports needs an API key: set APISPORTS_KEY in the environment."
            )
        # A plain User-Agent: API-Sports identifies callers by their key.
        self._http = httpx.Client(
            base_url=base_url,
            headers={"x-apisports-key": key, "User-Agent": f"awful/{__version__}"},
            timeout=timeout,
            transport=transport,
        )
        self._teams: dict[int, Team] | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def fetch(self, path: str, **params: Any) -> dict[str, Any]:
        """The raw JSON response for an endpoint, e.g. fetch("games", league=1, season=2024).

        API-Sports answers most problems (a bad key, a season the plan doesn't cover, the
        daily limit) with HTTP 200 and an "errors" object, so both are checked."""
        try:
            response = self._http.get(path, params=params)
            data = response.json()
        except httpx.HTTPError as exc:
            raise ApiSportsError(f"Could not reach API-Sports: {exc}") from exc
        except ValueError as exc:
            raise ApiSportsError("API-Sports returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise ApiSportsError(f"Unexpected API-Sports response for {path!r}")
        errors = data.get("errors")
        if errors:
            messages = errors.values() if isinstance(errors, dict) else errors
            text = " ".join(str(m) for m in messages)
            if isinstance(errors, dict) and "plan" in errors:
                raise SeasonUnavailable(f"API-Sports: {text}")
            raise ApiSportsError(f"API-Sports: {text}")
        if response.status_code != 200:
            raise ApiSportsError(f"API-Sports returned HTTP {response.status_code}")
        if not isinstance(data.get("response"), list):
            raise ApiSportsError(f"Unexpected API-Sports response for {path!r}")
        return data

    # --- teams -----------------------------------------------------------------

    def _team_map(self) -> dict[int, Team]:
        """API-Sports team id -> awful Team (fetched once per client)."""
        if self._teams is None:
            self._teams = {}
            for item in self.fetch("teams")["response"]:
                self._teams[int(item["id"])] = team_from_api(item)
        return self._teams

    def teams(self) -> list[Team]:
        return sorted(self._team_map().values(), key=lambda t: t.id)

    # --- games -----------------------------------------------------------------

    def games(self, year: int) -> list[Game]:
        """Every game of `year`, in awful's terms. Raises SeasonUnavailable if the
        account's plan doesn't cover the season."""
        raw = self.fetch("games", league=AFL_LEAGUE, season=year)["response"]
        return games_from_api(raw, year, self._team_map())


def team_from_api(item: dict[str, Any]) -> Team:
    """An API-Sports team as an awful Team, with Squiggle's id and name where known."""
    name = str(item["name"]).strip()
    known = CLUBS.get(name)
    if known:
        team_id, squiggle_name, abbrev, debut = known
        return Team(team_id, squiggle_name, abbrev, debut, 9999)
    letters = "".join(ch for ch in name.upper() if ch.isalpha())
    return Team(TEAM_ID_OFFSET + int(item["id"]), name, letters[:3] or "???", 0, 9999)


def venue_from_api(name: str | None) -> str:
    """API-Sports' ground name as awful's canonical one ("" if it gave none)."""
    if not name:
        return ""
    name = name.strip()
    return canonical(VENUES.get(name, name))


def _status(item: dict[str, Any]) -> str:
    return str((item.get("status") or {}).get("short") or "").upper()


def _is_postseason(item: dict[str, Any]) -> bool:
    label = str(item.get("round") or "").replace(" ", "").lower()
    return "postseason" in label or "final" in label


def games_from_api(
    raw: list[dict[str, Any]], year: int, teams: dict[int, Team] | None = None
) -> list[Game]:
    """API-Sports games for `year` as awful Games (see the module notes)."""
    teams = teams or {}
    kept = [g for g in raw if _status(g) not in LEFT_OUT]
    kept.sort(key=lambda g: (int(g.get("timestamp") or 0), int(g["game"]["id"])))

    labelled = [g for g in kept if _is_postseason(g)]
    if labelled:
        finals = labelled
    elif len(kept) > FINALS_GAMES and all(_status(g) in FINISHED for g in kept):
        finals = kept[-FINALS_GAMES:]  # a finished season with no labels: its last nine
    else:
        finals = []
    melbourne_clock = _uses_melbourne_clock(kept)
    final_ids = {id(g) for g in finals}
    home_and_away = [g for g in kept if id(g) not in final_ids]

    games = []
    last_round = -1
    for item in home_and_away:
        week = item.get("week")
        if week is None:
            raise ApiSportsError(f"API-Sports game {item['game']['id']} has no round")
        number = int(week)
        last_round = max(last_round, number)
        name = "Opening Round" if number == 0 else f"Round {number}"
        games.append(_game(item, year, number, name, 0, teams, melbourne_clock))

    # Finals, in kickoff order, fill Finals Week 1, the semis, the prelims, then the GF.
    slots = [(week, name, code) for week, (count, name, code) in enumerate(FINALS, 1)
             for _ in range(count)]  # fmt: skip
    top_four = _top_four(games)
    for index, item in enumerate(finals):
        week, name, code = slots[min(index, len(slots) - 1)]
        game = _game(item, year, last_round + week, name, code, teams, melbourne_clock)
        if week == 1 and {game.hteam_id, game.ateam_id} <= top_four:
            game = replace(game, is_final=QUALIFYING_FINAL)
        games.append(game)
    return games


def _top_four(games: list[Game]) -> set[int | None]:
    """The top four of the home-and-away ladder (4 points a win, 2 a draw, then
    percentage); empty until every home-and-away game is played."""
    if not games or not all(g.is_complete for g in games):
        return set()
    points: dict[int, int] = {}
    scored: dict[int, list[int]] = {}  # team -> [for, against]
    for g in games:
        if g.hteam_id is None or g.ateam_id is None:
            continue
        sides = ((g.hteam_id, g.hscore, g.ascore), (g.ateam_id, g.ascore, g.hscore))
        for team, own, other in sides:
            points[team] = points.get(team, 0) + (4 if own > other else 2 if own == other else 0)
            totals = scored.setdefault(team, [0, 0])
            totals[0] += own
            totals[1] += other

    def rank(team: int) -> tuple[int, float]:
        made, conceded = scored[team]
        return (points[team], made / conceded if conceded else 0.0)

    return set(sorted(points, key=rank, reverse=True)[:4])


def _uses_melbourne_clock(raw: list[dict[str, Any]]) -> bool:
    """Whether a season's "UTC" kickoff times are really Melbourne clock times."""
    stamps = [int(g["timestamp"]) for g in raw if g.get("timestamp")]
    hours = [datetime.fromtimestamp(stamp, UTC).hour for stamp in stamps]
    late = sum(10 <= hour < 22 for hour in hours)
    return bool(hours) and late > len(hours) / 2


def _kickoff(item: dict[str, Any], melbourne_clock: bool) -> datetime:
    start = datetime.fromtimestamp(int(item.get("timestamp") or 0), tz=UTC)
    if melbourne_clock:
        start = start.replace(tzinfo=None).replace(tzinfo=MELBOURNE).astimezone(UTC)
    return start


def _team_id(side: dict[str, Any] | None, teams: dict[int, Team]) -> int | None:
    if not side or side.get("id") is None:
        return None
    api_id = int(side["id"])
    if api_id in teams:
        return teams[api_id].id
    return team_from_api({"id": api_id, "name": side.get("name") or ""}).id


def _game(
    item: dict[str, Any],
    year: int,
    number: int,
    name: str,
    final: int,
    teams: dict[int, Team],
    melbourne_clock: bool = False,
) -> Game:
    status = _status(item)
    scores = item.get("scores") or {}
    hscore = int((scores.get("home") or {}).get("score") or 0)
    ascore = int((scores.get("away") or {}).get("score") or 0)
    if status in FINISHED:
        complete = 100
    elif status in NOT_STARTED or not status:
        complete = 0
    else:
        complete = IN_PLAY.get(status, 50)
    sides = item.get("teams") or {}
    home, away = _team_id(sides.get("home"), teams), _team_id(sides.get("away"), teams)
    winner = None
    if complete == 100 and hscore != ascore:
        winner = home if hscore > ascore else away
    return Game(
        id=GAME_ID_OFFSET + int(item["game"]["id"]),
        year=year,
        round=number,
        roundname=name,
        is_final=final,
        start=_kickoff(item, melbourne_clock),
        venue=venue_from_api(item.get("venue")),
        hteam_id=home,
        ateam_id=away,
        hscore=hscore if complete else 0,
        ascore=ascore if complete else 0,
        complete=complete,
        winner_id=winner,
        updated="",
    )
