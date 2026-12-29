# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

import socket
import time
from datetime import UTC, datetime

import httpx
import pytest
from conftest import squiggle_transport
from typer.testing import CliRunner

import awful.cli
from awful import __version__, db
from awful.cli import app
from awful.config import default_db_path
from awful.squiggle import SquiggleClient
from awful.web import api

runner = CliRunner()


@pytest.fixture
def squiggle(monkeypatch):
    """Point the CLI at saved fixtures; set .overrides to simulate failures."""

    class Fake:
        overrides: dict = {}

    def client():
        return SquiggleClient(transport=squiggle_transport(overrides=Fake.overrides))

    monkeypatch.setenv("AWFUL_USER", "tests@example.com")

    monkeypatch.setattr(awful.cli, "_client", client)
    return Fake


def test_help_lists_commands():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for text in ("update", "round", "engines", "--db"):
        assert text in result.output


@pytest.mark.parametrize("flag", ["--version", "-v"])
def test_version(flag):
    result = runner.invoke(app, [flag])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_round_rejects_negative():
    assert runner.invoke(app, ["round", "--", "-1"]).exit_code != 0


def test_default_without_data_says_how_to_get_it(squiggle, monkeypatch):
    monkeypatch.setattr(awful.cli, "_client", never_called)
    result = runner.invoke(app, [])
    assert result.exit_code == 1
    assert "No AFL data yet" in result.output and "awful update" in result.output
    assert not default_db_path().exists()  # an empty one would get in setup.sh's way


def test_default_never_contacts_squiggle(squiggle, monkeypatch):
    runner.invoke(app, ["update"])
    conn = db.connect(default_db_path())
    db.set_last_sync(conn, datetime(2000, 1, 1, tzinfo=UTC))  # long ago: used to trigger a check
    conn.commit()
    conn.close()
    monkeypatch.setattr(awful.cli, "_client", never_called)
    result = runner.invoke(app, [], env={"COLUMNS": "100"})
    assert result.exit_code == 0, result.output


def never_called():
    raise AssertionError("plain awful contacted Squiggle")


def test_db_option(squiggle, tmp_path):
    path = tmp_path / "custom.db"
    assert runner.invoke(app, ["--db", str(path), "update"]).exit_code == 0
    assert path.exists()
    assert not default_db_path().exists()


def test_update_reports_success(squiggle):
    result = runner.invoke(app, ["update"])
    assert result.exit_code == 0
    assert "Up to date" in result.output


def test_offline_with_no_data_fails_clearly(squiggle):
    squiggle.overrides = {"teams": httpx.ConnectError("offline")}
    result = runner.invoke(app, ["update"])
    assert result.exit_code == 1
    assert "Couldn't download AFL data" in result.output


def test_offline_with_data_shows_stale_notice(squiggle):
    runner.invoke(app, ["update"])
    squiggle.overrides = {"teams": httpx.ConnectError("offline")}
    result = runner.invoke(app, ["update"])
    assert result.exit_code == 1
    assert "Stale data" in result.output
    # Plain `awful` works from local data, and never contacts Squiggle itself.
    assert runner.invoke(app, []).exit_code == 0


@pytest.mark.parametrize(
    ("years", "expected"),
    [([2027], "2027"), ([2027, 2025], "2025, 2027"), ([2019, 2017, 2018], "2017–2019")],
)
def test_format_years(years, expected):
    assert awful.cli._format_years(years) == expected


def test_round_with_year(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["round", "2026", "0"], env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    assert "2026 · Opening Round" in result.output
    assert "Sydney" in result.output and "SYD by 63" in result.output
    assert "20.12 (132)  –  10.9 (69)" in result.output
    assert all(name in result.output for name in ("Ladder", "Home Ground", "Streak", "Break"))


def test_round_drops_goals_and_behinds_when_narrow(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["round", "2026", "0"], env={"COLUMNS": "60"})
    assert result.exit_code == 0, result.output
    assert "132–69" in result.output and "20.12" not in result.output


def test_round_without_year_uses_season_being_shown(squiggle, monkeypatch):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["round", "1"])
    assert result.exit_code == 0
    # In the off-season the CLI shows next season; outside it, the current one.
    assert "· Round 1" in result.output


def test_round_missing_fails_clearly(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["round", "2026", "30"])
    assert result.exit_code == 1
    assert "No 2026 round 30" in result.output


def test_round_outside_stored_seasons_explains(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["round", "1990", "1"])
    assert result.exit_code == 1
    assert "last 10 completed seasons" in result.output


def test_round_usage():
    result = runner.invoke(app, ["round", "--help"])
    assert "[YEAR] ROUND" in result.output
    assert runner.invoke(app, ["round"]).exit_code != 0


# --- awful team (SPEC R51) --------------------------------------------------------


def test_team_shows_its_season_round_by_round(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["team", "sydney", "2026"], env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0].startswith("2026 · Sydney")
    assert "Rd" in lines[3] and "Tip" in lines[3] and "Ladder" in lines[3]
    opening = next(line for line in lines if line.lstrip().startswith("OR "))
    assert "Sydney" in opening and ("Won by" in opening or "Lost by" in opening)
    assert " (" in opening  # goals.behinds (points)
    assert "1st" in opening  # Sydney topped the ladder after the Opening Round
    tipping = lines[1]
    assert tipping.startswith("awful tipped Sydney correctly ") and "% of the time" in tipping
    right, games = (int(n) for n in tipping.split()[-4:-1:2])  # "17 of 22 games"
    assert f"{round(100 * right / games)}%" in tipping


def test_team_takes_an_abbreviation_and_narrows_for_small_terminals(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["team", "SYD", "2026"], env={"COLUMNS": "60"})
    assert result.exit_code == 0, result.output
    assert "Sydney" not in result.output.splitlines()[4]  # abbreviations only
    assert all(len(line) <= 60 for line in result.output.splitlines())


def test_team_unknown_name_lists_the_teams(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["team", "nobody", "2026"])
    assert result.exit_code == 1
    assert "No team called 'nobody' played in 2026" in result.output
    assert "Sydney" in result.output


def test_team_unknown_season_is_reported(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["team", "sydney", "1999"])
    assert result.exit_code == 1
    assert "No 1999 season" in result.output


def test_team_usage():
    assert "TEAM [YEAR]" in runner.invoke(app, ["team", "--help"]).output
    assert runner.invoke(app, ["team"]).exit_code != 0


# --- awful ladder (SPEC R25) ----------------------------------------------------


def test_table_after_round(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["ladder", "2026", "0"], env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    assert (
        "2026 · Premiership table" in result.output and "after the Opening Round" in result.output
    )
    sydney = next(line for line in result.output.splitlines() if "Sydney" in line)
    assert sydney.split()[0] == "1" and "191.3" in sydney and sydney.split()[-1] == "4"


def test_table_for_whole_season(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["ladder", "2026"], env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    assert "Premiership table" in result.output and "For" in result.output
    assert "final" in result.output.splitlines()[0]
    rows = [line for line in result.output.splitlines()[1:] if line[:3].strip().isdigit()]
    assert len(rows) == 18 and "Fremantle" in rows[0]


def test_table_before_the_season_shows_last_final_table(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["ladder", "2027"], env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    title = result.output.splitlines()[0]
    assert "2026 · Premiership table" in title and "2027 season yet to start" in title
    assert "Fremantle" in result.output.splitlines()[3]


def test_table_with_games_to_play_is_predicted_like_the_web(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["ladder", "2027", "3"], env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert "2027 · Predicted table" in lines[0] and "games tipped by awful" in lines[0]
    assert "count as awful tips them" in result.output
    assert "For" not in result.output and "%" not in result.output  # no scores to tip
    rows = [line for line in lines[1:] if line[:3].strip().isdigit()]
    conn = db.connect(default_db_path())
    web = api.ladder_detail(conn, 2027, 3)
    conn.close()
    assert web["predicted"] and web["label"] in lines[0]
    assert [row.split()[-1] for row in rows] == [str(r["points"]) for r in web["rows"]]
    assert [r["team"]["display"] in row for r, row in zip(web["rows"], rows, strict=True)] == [
        True
    ] * 18


def test_table_missing_season_and_round(squiggle):
    runner.invoke(app, ["update"])
    missing = runner.invoke(app, ["ladder", "1990"])
    assert missing.exit_code == 1 and "No 1990 season" in missing.output
    assert runner.invoke(app, ["ladder", "2026", "30"]).exit_code == 1


def test_table_usage():
    assert "[YEAR [ROUND]]" in runner.invoke(app, ["ladder", "--help"]).output


def test_table_defaults_to_this_year(squiggle, monkeypatch):
    runner.invoke(app, ["update"])
    monkeypatch.setattr(awful.cli, "season_year", lambda: 2026)
    result = runner.invoke(app, ["ladder"], env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[0].startswith("2026 · Premiership table")


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["update"],
        ["round"],
        ["ladder"],
        ["engines"],
        ["engines", "explain"],
        ["consensus"],
        ["consensus", "set"],
        ["consensus", "reset"],
    ],
)
def test_short_help_option_everywhere(args):
    short, long = runner.invoke(app, [*args, "-h"]), runner.invoke(app, [*args, "--help"])
    assert short.exit_code == 0 and "Usage:" in short.output
    assert short.output == long.output


# --- awful consensus (SPEC R20) ------------------------------------------------


def test_consensus_shows_defaults(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "c.db"), "consensus"])
    assert result.exit_code == 0, result.output
    assert "Ladder" in result.output and "3%" in result.output
    assert "Margin Rating" in result.output and "25%" in result.output
    assert all(
        n in result.output for n in ("Streak", "Head to Head", "Break", "Travel", "Elo", "5%")
    )
    assert "default" in result.output


def test_consensus_set_persists(tmp_path):
    path = str(tmp_path / "c.db")
    args = ["consensus", "set", "ladder=60", "Home Ground=25", "streak=15", "head to head=0"]
    args += ["break=0", "travel=0"]
    result = runner.invoke(app, ["--db", path, *args])
    assert result.exit_code == 0, result.output
    shown = runner.invoke(app, ["--db", path, "consensus"]).output
    assert "60%" in shown and "25%" in shown and "15%" in shown and "custom" in shown


def test_consensus_set_rebalances_unmentioned(tmp_path):
    from awful.engines import engine_classes

    # Tipping Odds is left out: this database has no odds.
    defaults = {
        cls.name: cls.default_weight for cls in engine_classes() if cls.name != "Tipping Odds"
    }
    ladder = 100 - (100 - defaults["Ladder"]) / 2  # leaves the others exactly half as much
    path = str(tmp_path / "c.db")
    result = runner.invoke(app, ["--db", path, "consensus", "set", f"Ladder={ladder}"])
    assert result.exit_code == 0, result.output
    assert f"Adjusted Home Ground to {defaults['Home Ground'] / 2:g}%" in result.output
    conn = db.connect(tmp_path / "c.db")
    weights = db.engine_weights(conn)
    conn.close()
    # The others keep their proportions to each other within what's left.
    expected = {name: weight / 2 for name, weight in defaults.items()} | {"Ladder": ladder}
    assert weights == pytest.approx(expected)


@pytest.mark.parametrize(
    "args",
    [
        ["Ladder=70", "Home Ground=20", "Streak=20", "Head to Head=0", "Break=0", "Travel=0"],
        ["Ladder=80", "Home Ground=30"],
        ["Nope=10"],
        ["Ladder=abc"],
        ["Ladder=120"],
        ["Ladder"],
    ],
)
def test_consensus_set_rejects_bad_input(tmp_path, args):
    path = str(tmp_path / "c.db")
    result = runner.invoke(app, ["--db", path, "consensus", "set", *args])
    assert result.exit_code != 0
    conn = db.connect(tmp_path / "c.db")
    assert db.engine_weights(conn) == {}
    conn.close()


def test_consensus_reset(tmp_path):
    path = str(tmp_path / "c.db")
    runner.invoke(app, ["--db", path, "consensus", "set", "Ladder=90"])
    result = runner.invoke(app, ["--db", path, "consensus", "reset"])
    assert result.exit_code == 0
    assert "25%" in result.output and "custom" not in result.output


# --- awful engines (SPEC R9) ---------------------------------------------------


def test_engines_command(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["engines"], env={"COLUMNS": "100"})
    assert result.exit_code == 0, result.output
    assert "Engine results" in result.output and "Consensus" in result.output
    assert "2026" in result.output and "Accuracy by season" in result.output


def test_default_falls_back_to_engine_results(squiggle, monkeypatch):
    runner.invoke(app, ["update"])
    monkeypatch.setattr(awful.cli, "round_to_show", lambda conn: None)
    result = runner.invoke(app, [], env={"COLUMNS": "100"})
    assert result.exit_code == 0, result.output
    assert "Engine results" in result.output


@pytest.mark.parametrize("args", [["--help"], ["round", "--help"], ["consensus", "set", "--help"]])
def test_help_has_no_type_placeholders(args):
    result = runner.invoke(app, args)
    assert (
        result.exit_code == 0 and "<bool>" not in result.output and "BOOLEAN" not in result.output
    )


def test_corrupt_database_fails_clearly(tmp_path):
    path = tmp_path / "bad.db"
    path.write_text("not a database")
    result = runner.invoke(app, ["--db", str(path), "round", "2026", "1"])
    assert result.exit_code == 1
    assert "Couldn't open the database" in result.output and "Traceback" not in result.output


def test_ctrl_c_exits_tidily(monkeypatch):
    def interrupted():
        raise KeyboardInterrupt

    monkeypatch.setattr(awful.cli, "app", interrupted)
    with pytest.raises(SystemExit) as exit_:
        awful.cli.run()
    assert exit_.value.code == 130


def test_typer_ctrl_c_exit_is_reported(monkeypatch):
    def interrupted():
        raise SystemExit(130)

    printed = []
    monkeypatch.setattr(awful.cli, "app", interrupted)
    monkeypatch.setattr(awful.cli.err_console, "print", lambda *a, **k: printed.append(a))
    with pytest.raises(SystemExit) as exit_:
        awful.cli.run()
    assert exit_.value.code == 130 and "Interrupted" in str(printed)


# --- awful engines explain ------------------------------------------------------


def test_engines_explain_covers_every_engine_and_the_consensus(tmp_path):
    from awful.engines import engine_classes

    result = runner.invoke(
        app, ["--db", str(tmp_path / "e.db"), "engines", "explain"], env={"COLUMNS": "100"}
    )
    assert result.exit_code == 0, result.output
    assert "How the engines work" in result.output
    for cls in engine_classes():
        # Tipping Odds is left out: this database has no odds.
        assert (f"{cls.name}  ·" in result.output) == (cls.name != "Tipping Odds")
    assert "Consensus  ·  how the engines are combined" in result.output
    # Heaviest weight first.
    assert result.output.index("Margin Rating  ·") < result.output.index("Ladder  ·")


def test_engines_explain_one_engine_ignores_case(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "e.db"), "engines", "explain", "elo"])
    assert result.exit_code == 0, result.output
    assert "Elo  ·" in result.output and "1500" in result.output
    assert "Ladder  ·" not in result.output and "Consensus  ·" not in result.output


def test_engines_explain_unknown_engine(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "e.db"), "engines", "explain", "Nope"])
    assert result.exit_code == 1
    assert "No engine called 'Nope'" in result.output and "explain" in result.output


def test_every_engine_has_an_explanation():
    from awful.engines import engine_classes

    for cls in engine_classes():
        headings = [heading for heading, _ in cls.explanation]
        assert "Idea" in headings and "Tips" in headings, cls.name


@pytest.fixture
def melbourne_time(monkeypatch):
    """Run in Melbourne's local time, then put the process's time zone back."""
    monkeypatch.setenv("TZ", "Australia/Melbourne")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.parametrize(
    ("last", "expected"),
    [
        (datetime(2026, 12, 22, 1, tzinfo=UTC), "today"),
        (datetime(2026, 12, 20, 23, tzinfo=UTC), "yesterday"),
        (datetime(2026, 12, 15, 12, tzinfo=UTC), "7 days ago"),  # 15 Dec 11pm in Melbourne
    ],
)
def test_updated_note_says_how_long_ago(last, expected, melbourne_time):
    note = awful.cli._updated_note(last, now=datetime(2026, 12, 22, 3, tzinfo=UTC))
    assert f"Data last updated {expected} (" in note and "awful update" in note


def test_default_warns_when_the_first_download_didnt_finish(squiggle):
    squiggle.overrides = {"games_2026": httpx.ConnectError("offline")}
    assert runner.invoke(app, ["update"]).exit_code == 1
    result = runner.invoke(app, [], env={"COLUMNS": "100"})
    assert result.exit_code == 0, result.output
    assert "Some seasons are missing" in result.output and "awful update" in result.output
    assert "Data last updated" not in result.output


def test_default_says_when_data_was_last_updated(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, [], env={"COLUMNS": "100"})
    assert result.exit_code == 0, result.output
    assert "Data last updated today" in result.output


def test_retune_minimum_too_big_for_the_engines(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["retune", "--min", "10"])
    assert result.exit_code == 1
    assert "can't each have at least 10%" in result.output and "--min 8" in result.output


def test_no_weight_for_an_engine_without_its_data(squiggle):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, ["consensus", "set", "Tipping Odds=20"])
    assert result.exit_code == 2
    assert "update-odds" in result.output
    conn = db.connect(default_db_path())
    assert db.engine_weights(conn) == {}
    conn.close()


@pytest.mark.parametrize("args", [["team"], ["grounds"], ["engines", "explain"]])
def test_square_brackets_in_a_name_are_shown_as_typed(squiggle, args):
    runner.invoke(app, ["update"])
    result = runner.invoke(app, [*args, "[/x]"], env={"COLUMNS": "200"})
    assert result.exit_code == 1
    assert "'[/x]'" in result.output


def test_serve_listens_on_ipv6(squiggle, monkeypatch):
    try:
        with socket.create_server(("::1", 0), family=socket.AF_INET6) as free:
            port = free.getsockname()[1]
    except OSError:
        pytest.skip("no IPv6 here")
    runner.invoke(app, ["update"])
    served = []
    monkeypatch.setattr("uvicorn.run", lambda app, **options: served.append(options["host"]))
    result = runner.invoke(app, ["serve", "--host", "::1", "--port", str(port)])
    assert result.exit_code == 0, result.output
    assert served == ["::1"] and f"http://[::1]:{port}" in result.output


def test_static_reports_a_damaged_database(tmp_path):
    path = tmp_path / "bad.db"
    path.write_text("not a database")
    result = runner.invoke(app, ["--db", str(path), "static", str(tmp_path / "site")])
    assert result.exit_code == 1
    assert "couldn't be read" in result.output


def test_read_only_and_locked_databases_fail_clearly(squiggle, monkeypatch):
    runner.invoke(app, ["update"])
    connect = db.connect

    def read_only(path):
        conn = connect(path)
        conn.execute("PRAGMA query_only = ON")
        return conn

    monkeypatch.setattr(db, "connect", read_only)
    for args in (["consensus", "set", "Ladder=50"], ["consensus", "reset"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 1 and isinstance(result.exception, SystemExit)
        assert "Couldn't use the database" in result.output and "readonly" in result.output


def test_damaged_pages_fail_clearly(squiggle, tmp_path):
    runner.invoke(app, ["update"])
    path = default_db_path()
    size = path.stat().st_size
    with path.open("r+b") as f:
        f.seek(4096)  # the first page, with the schema, stays good
        f.write(b"\xff" * (size - 4096))
    for args in ([], ["round", "2026", "1"], ["static", str(tmp_path / "site")]):
        result = runner.invoke(app, args)
        assert result.exit_code == 1 and isinstance(result.exception, SystemExit), args
        assert "Couldn't use the database" in result.output


def test_team_takes_the_name_awful_shows(squiggle):
    runner.invoke(app, ["update"])
    for name in ("GWS Giants", "gws g", "Greater"):
        result = runner.invoke(app, ["team", name, "2026"])
        assert result.exit_code == 0 and "GWS Giants" in result.output, result.output
    result = runner.invoke(app, ["team", "west", "2026"])
    assert result.exit_code == 1
    assert "could be any of: West Coast, Western Bulldogs" in result.output


def test_consensus_set_reports_the_total_asked_for(tmp_path):
    args = ["--db", str(tmp_path / "awful.db"), "consensus", "set"]
    result = runner.invoke(app, [*args, "Ladder=60", "Elo=50"])
    assert result.exit_code == 1 and "these come to 110%" in result.output
    # 0.4 + 32.2 + 67.4 is a hair over 100 in floating point.
    result = runner.invoke(app, [*args, "Elo=0.4", "Form=32.2", "Streak=67.4"])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    "args", [["round", "2026", "9" * 20], ["ladder", "9" * 20], ["retune", "--seed", "-1"]]
)
def test_numbers_out_of_range_are_usage_errors(tmp_path, args):
    result = runner.invoke(app, ["--db", str(tmp_path / "awful.db"), *args])
    assert result.exit_code == 2, result.output
