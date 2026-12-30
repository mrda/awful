# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Tipping reminders for a calendar (SPEC R56): `awful calendar`."""

import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from builders import ANTS, BEES, CATS, DOGS, TEAMS, game, store
from typer.testing import CliRunner

from awful import db
from awful.calendar_file import calendar_text, season_reminders, workday_before
from awful.cli import _round_list, app
from awful.rounds import season_year

runner = CliRunner()
ADELAIDE = ZoneInfo("Australia/Adelaide")
BEFORE = datetime(2027, 1, 1, tzinfo=UTC)


def at(rnd, start, home: int | None = ANTS, away: int | None = BEES, **kwargs):
    """An unplayed 2027 game starting at `start`, Adelaide time."""
    when = datetime.fromisoformat(start).replace(tzinfo=ADELAIDE).astimezone(UTC)
    return replace(game(2027, rnd, home, away, **kwargs), start=when)


SEASON = [
    at(1, "2027-03-18T19:00"),  # a Thursday night, in daylight saving
    at(1, "2027-03-20T14:00", CATS, DOGS),
    at(2, "2027-05-01T14:00"),  # a Saturday, after daylight saving
    at(3, "2027-05-10T15:00"),  # a Monday
    # Round 4's dates aren't set: every game at noon, ground time, on one day.
    at(4, "2027-07-05T11:30"),
    at(4, "2027-07-05T11:30", CATS, DOGS),
    # A final without its teams, and one with them.
    at(5, "2027-09-05T13:30", None, None, is_final=2),
    replace(at(6, "2027-09-25T14:00", is_final=6), roundname="Grand Final"),
]


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "awful.db")
    with connection:
        store(connection, SEASON)
    yield connection
    connection.close()


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2027, 3, 18), date(2027, 3, 17)),  # Thursday -> Wednesday
        (date(2027, 3, 20), date(2027, 3, 19)),  # Saturday -> Friday
        (date(2027, 3, 21), date(2027, 3, 19)),  # Sunday -> Friday
        (date(2027, 3, 22), date(2027, 3, 19)),  # Monday -> Friday
    ],
)
def test_workday_before(day, expected):
    assert workday_before(day) == expected


def test_reminders_are_8am_on_the_workday_before_each_round(conn):
    found = season_reminders(conn, 2027, BEFORE, ADELAIDE)
    assert [(r.name, f"{r.start:%a %d %b %H:%M}") for r in found.reminders] == [
        ("Round 1", "Wed 17 Mar 08:00"),
        ("Round 2", "Fri 30 Apr 08:00"),
        ("Round 3", "Fri 07 May 08:00"),
        ("Grand Final", "Fri 24 Sep 08:00"),
    ]
    assert found.undated == ["Round 4", "Round 5"]
    assert found.past == []


def test_reminders_already_gone_are_left_out(conn):
    now = datetime(2027, 3, 17, 8, tzinfo=ADELAIDE)
    found = season_reminders(conn, 2027, now, ADELAIDE)
    assert found.past == ["Round 1"]
    assert found.reminders[0].name == "Round 2"


def test_calendar_text(conn):
    found = season_reminders(conn, 2027, BEFORE, ADELAIDE)
    text = calendar_text(found.reminders, {t.id: t for t in TEAMS}, BEFORE)
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    lines = text.replace("\r\n ", "").split("\r\n")  # unfolded
    assert lines.count("BEGIN:VEVENT") == lines.count("END:VEVENT") == 4
    # 8am in Adelaide: UTC+10:30 in March, UTC+9:30 from April.
    starts = [line for line in lines if line.startswith("DTSTART")]
    assert starts[:2] == ["DTSTART:20270316T213000Z", "DTSTART:20270429T223000Z"]
    assert "DTEND:20270316T214500Z" in lines
    assert "SUMMARY:AFL tips due: Round 1" in lines
    assert (
        r"DESCRIPTION:First game: Ants v Bees\, Thursday 18 March at 7:00pm.\nFor awful's "
        "tips\\, run: awful round 2027 1"
    ) in lines
    assert not any("awful round 2027 6" in line for line in lines)  # not for finals


def test_entries_keep_their_uid_when_dates_change(conn):
    def fields(now, name):
        found = season_reminders(conn, 2027, now, ADELAIDE)
        return re.findall(rf"{name}:(\S+)", calendar_text(found.reminders, {}, now))

    later = BEFORE + timedelta(days=1)
    assert fields(BEFORE, "UID") == fields(later, "UID")
    assert len(set(fields(BEFORE, "UID"))) == 4
    assert int(fields(later, "SEQUENCE")[0]) > int(fields(BEFORE, "SEQUENCE")[0])


def test_round_list_shortens_runs():
    assert _round_list(["Round 1", "Round 3", "Round 4", "Round 5", "Grand Final"]) == (
        "Round 1, Rounds 3–5, Grand Final"
    )


# --- the command ----------------------------------------------------------------------


@pytest.fixture
def next_year(tmp_path):
    """A database whose season is always still to come, whenever the tests run."""
    year = datetime.now(UTC).year + 1
    path = tmp_path / "next.db"
    connection = db.connect(path)
    with connection:
        store(
            connection,
            [game(year, 1, ANTS, BEES), game(year, 9, None, None, is_final=1)],
        )
    connection.close()
    return path, year


def test_awful_calendar_writes_a_file(next_year, tmp_path, monkeypatch):
    path, year = next_year
    monkeypatch.chdir(tmp_path)
    file = tmp_path / f"awful-{year}.ics"
    for args in ([str(year)], []):  # the coming season is also the default
        file.unlink(missing_ok=True)
        result = runner.invoke(app, ["--db", str(path), "calendar", *args], env={"COLUMNS": "90"})
        assert result.exit_code == 0, result.output
        assert f"Wrote 1 entry to awful-{year}.ics" in result.output
        assert "left out: Round 9" in result.output
    assert "First game" in result.output
    written = file.read_bytes()
    assert b"SUMMARY:AFL tips due: Round 1\r\n" in written and b"\r\r\n" not in written
    file.unlink()
    narrow = runner.invoke(app, ["--db", str(path), "calendar"], env={"COLUMNS": "36"})
    assert "First game" not in narrow.output and "Round 1" in narrow.output


def test_awful_calendar_output_option(next_year, tmp_path):
    path, _ = next_year
    target = tmp_path / "tips.ics"
    result = runner.invoke(app, ["--db", str(path), "calendar", "-o", str(target)])
    assert result.exit_code == 0 and target.exists()
    missing = tmp_path / "nowhere" / "tips.ics"
    result = runner.invoke(app, ["--db", str(path), "calendar", "-o", str(missing)])
    assert result.exit_code == 1 and "Couldn't write" in result.output


def test_awful_calendar_with_nothing_to_add(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    connection = db.connect(tmp_path / "old.db")
    with connection:
        store(connection, [game(2020, 1, ANTS, BEES, 90, 80)])
    connection.close()
    result = runner.invoke(app, ["--db", "old.db", "calendar", "2020"])
    assert result.exit_code == 0 and "No 2020 rounds to add" in result.output
    assert not list(tmp_path.glob("*.ics"))
    result = runner.invoke(app, ["--db", "old.db", "calendar", "1999"])
    assert result.exit_code == 1 and "No 1999 season" in result.output


def test_later_seasons_work_the_same_way(tmp_path):
    """Nothing is tied to one year: 2028 is a leap year, with its own weekdays."""
    connection = db.connect(tmp_path / "awful.db")
    first = replace(game(2028, 1, ANTS, BEES), start=datetime(2028, 3, 1, 19, 30, tzinfo=ADELAIDE))
    with connection:
        store(connection, [first])
    found = season_reminders(connection, 2028, BEFORE, ADELAIDE)
    connection.close()
    # A Wednesday, so the day before is Tuesday 29 February.
    assert [f"{r.start:%a %d %b %Y %H:%M}" for r in found.reminders] == ["Tue 29 Feb 2028 08:00"]
    text = calendar_text(found.reminders, {}, BEFORE)
    assert "UID:awful-2028-1@awful.invalid" in text and "2027" not in text.split("DTSTART")[1]


@pytest.mark.parametrize(
    ("ahead", "hint"), [(0, "will fetch it"), (1, "will fetch it"), (3, "can fetch it from")]
)
def test_awful_calendar_without_a_fixture_yet(ahead, hint, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    year = season_year() + ahead
    result = runner.invoke(app, ["--db", "empty.db", "calendar", str(year)])
    assert result.exit_code == 1
    assert f"No {year} fixture" in result.output and hint in result.output
    assert not list(tmp_path.glob("*.ics"))


# --- running it again -------------------------------------------------------------------


def test_running_again_adds_only_the_new_rounds(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    year = season_year() + 1

    def fixture(*games):
        connection = db.connect(tmp_path / "awful.db")
        with connection:
            store(connection, list(games))
        connection.close()

    def run(*args):
        result = runner.invoke(
            app, ["--db", "awful.db", "calendar", str(year), *args], env={"COLUMNS": "200"}
        )
        assert result.exit_code == 0, result.output
        return result.output

    def rounds(name):
        return re.findall(rf"UID:awful-{year}-(\d+)@", (tmp_path / name).read_text())

    one, two = game(year, 1, ANTS, BEES), game(year, 2, ANTS, CATS)
    fixture(one, two, game(year, 3, None, None, is_final=1))
    run()
    first = (tmp_path / f"awful-{year}.ics").read_bytes()

    output = run()  # nothing new: no file
    assert f"No more {year} rounds" in output and "Rounds 1–2" in output
    assert len(list(tmp_path.glob("*.ics"))) == 1

    # Round 3 is confirmed, and round 2 moves a week.
    moved = replace(two, start=two.start + timedelta(weeks=1))
    three = replace(game(year, 3, ANTS, DOGS), start=two.start + timedelta(weeks=3))
    fixture(one, moved, three)
    output = run()
    assert f"Wrote 1 entry to awful-{year}-2.ics" in output
    assert "Round 2 has moved" in output and "Round 1 has moved" not in output
    assert rounds(f"awful-{year}-2.ics") == ["3"]
    assert (tmp_path / f"awful-{year}.ics").read_bytes() == first  # left alone

    fixture(one, moved, three, replace(three, id=10**7, round=4, roundname="Round 4"))
    assert f"awful-{year}-3.ics" in run()
    assert rounds(f"awful-{year}-3.ics") == ["4"]

    # A file awful didn't write is never overwritten either.
    (tmp_path / "mine.ics").write_text("not a calendar")
    assert "mine-2.ics" in run("-o", "mine.ics")
    assert rounds("mine-2.ics") == ["1", "2", "3", "4"]
    assert (tmp_path / "mine.ics").read_text() == "not a calendar"


def test_git_ignores_calendar_files():
    ignored = (Path(__file__).parent.parent / ".gitignore").read_text().splitlines()
    assert "*.ics" in ignored
