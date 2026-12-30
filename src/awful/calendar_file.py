# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""A calendar file of tipping reminders, one for each round of a season (SPEC R56).

Each entry is at 8am on the last workday before the day of the round's first game. The
file is iCalendar (RFC 5545), which Google Calendar, Apple Calendar and Outlook import.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from pathlib import Path

from awful import db
from awful.roundinfo import display_name
from awful.rounds import dates_unconfirmed
from awful.squiggle import Game, Team

REMINDER_TIME = time(8)
REMINDER_LENGTH = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class Reminder:
    year: int
    number: int
    name: str  # the round's name, e.g. "Round 1" or "Grand Final"
    start: datetime  # when the entry is, in the reader's time zone
    first_game: Game
    bounce: datetime  # when the first game starts, in the same zone


@dataclass(frozen=True, slots=True)
class SeasonReminders:
    reminders: list[Reminder] = field(default_factory=list)
    undated: list[str] = field(default_factory=list)  # rounds whose dates aren't set yet
    past: list[str] = field(default_factory=list)  # rounds whose reminder has gone by


def workday_before(day: date) -> date:
    """The last Monday-to-Friday day before `day`. Public holidays count as workdays."""
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _undated(games: list[Game]) -> bool:
    """Whether a round's dates are still to be set. Finals get theirs, along with their
    teams, only once the games before them are played."""
    return dates_unconfirmed(games) or any(
        g.is_final and (g.hteam_id is None or g.ateam_id is None) for g in games
    )


def season_reminders(
    conn: sqlite3.Connection, year: int, now: datetime, tz: tzinfo | None = None
) -> SeasonReminders:
    """A reminder for each round of `year` still to come, finals included, in order.

    Days and times are in `tz`, or this computer's time zone if None.
    """
    rounds: dict[int, list[Game]] = {}
    for game in db.season_games(conn, year):  # in start order
        rounds.setdefault(game.round, []).append(game)
    found = SeasonReminders()
    for number, games in sorted(rounds.items()):
        first = games[0]
        if _undated(games):
            found.undated.append(first.roundname)
            continue
        bounce = first.start.astimezone(tz)
        day = workday_before(bounce.date())
        start = datetime.combine(day, REMINDER_TIME, tzinfo=tz).astimezone(tz)
        if start <= now:
            found.past.append(first.roundname)
            continue
        found.reminders.append(Reminder(year, number, first.roundname, start, first, bounce))
    return found


# --- the file -------------------------------------------------------------------------


def _utc(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _text(value: str) -> str:
    """`value` as iCalendar text."""
    for char in ("\\", ";", ","):
        value = value.replace(char, "\\" + char)
    return value.replace("\n", "\\n")


def _fold(line: str) -> str:
    """`line` split so no part is over 75 bytes, as the format requires."""
    parts, part, size = [], "", 0
    for char in line:
        width = len(char.encode())
        if size + width > 75:
            parts.append(part)
            part, size = " ", 1
        part += char
        size += width
    return "\r\n".join([*parts, part])


def _description(reminder: Reminder, teams: dict[int, Team]) -> str:
    game = reminder.first_game

    def name(team_id: int | None) -> str:
        team = teams.get(team_id) if team_id is not None else None
        return display_name(team.name) if team else "To be decided"

    start = reminder.bounce
    when = f"{start:%A} {start.day} {start:%B} at {start:%I:%M%p}".replace(" at 0", " at ")
    when = when[:-2] + when[-2:].lower()
    text = f"First game: {name(game.hteam_id)} v {name(game.ateam_id)}, {when}."
    if not game.is_final:  # awful round only shows home-and-away rounds
        text += f"\nFor awful's tips, run: awful round {reminder.year} {reminder.number}"
    return text


def calendar_text(reminders: list[Reminder], teams: dict[int, Team], now: datetime) -> str:
    """The reminders as an iCalendar file.

    Times are in UTC, so they need no time zone rules. A round keeps the same UID every
    time, with a rising SEQUENCE, so a calendar can tell a changed entry from a new one.
    """
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//awful//AFL tipping reminders//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for r in reminders:
        lines += [
            "BEGIN:VEVENT",
            f"UID:awful-{r.year}-{r.number}@awful.invalid",
            f"DTSTAMP:{_utc(now)}",
            f"SEQUENCE:{int(now.timestamp()) // 60}",
            f"DTSTART:{_utc(r.start)}",
            f"DTEND:{_utc(r.start + REMINDER_LENGTH)}",
            f"SUMMARY:{_text(f'AFL tips due: {r.name}')}",
            f"DESCRIPTION:{_text(_description(r, teams))}",
            "TRANSP:TRANSPARENT",  # doesn't show you as busy
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_text(f'AFL tips due: {r.name}')}",
            "TRIGGER:PT0M",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(_fold, lines)) + "\r\n"


# --- files made earlier ----------------------------------------------------------------


def earlier_files(path: Path) -> list[Path]:
    """`path` and its numbered follow-ups (awful-2027.ics, awful-2027-2.ics, ...) that
    exist, in order."""
    numbered = re.compile(rf"{re.escape(path.stem)}-([1-9]\d*){re.escape(path.suffix)}")
    found = [(1, path)] if path.exists() else []
    if path.parent.is_dir():
        for other in path.parent.iterdir():
            match = numbered.fullmatch(other.name)
            if match and int(match[1]) > 1:
                found.append((int(match[1]), other))
    return [file for _, file in sorted(found)]


def next_file(path: Path, earlier: list[Path]) -> Path:
    """Where to write next: `path` itself, or the number after the last of `earlier`."""
    if not earlier:
        return path
    last = earlier[-1]
    number = 1 if last == path else int(last.stem.rpartition("-")[2])
    return path.with_name(f"{path.stem}-{number + 1}{path.suffix}")


def rounds_in(files: list[Path], year: int) -> dict[int, datetime]:
    """The rounds of `year` with a reminder in `files`, and when it is (the latest file's,
    if a round is in several). Anything awful didn't write is passed over."""
    rounds: dict[int, datetime] = {}
    for file in files:
        text = re.sub(r"\r?\n[ \t]", "", file.read_text(encoding="utf-8", errors="replace"))
        for event in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, flags=re.DOTALL):
            uid = re.search(rf"^UID:awful-{year}-(\d+)@awful\.invalid\s*$", event, re.MULTILINE)
            start = re.search(r"^DTSTART:(\d{8}T\d{6})Z\s*$", event, re.MULTILINE)
            if uid and start:
                when = datetime.strptime(start[1], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
                rounds[int(uid[1])] = when
    return rounds
