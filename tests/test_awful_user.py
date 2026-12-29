# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""AWFUL_USER (SPEC R12): the email address sent to Squiggle, required to update."""

import pytest
from typer.testing import CliRunner

import awful.cli
from awful import config
from awful.cli import app
from awful.config import awful_user, is_email, user_agent
from awful.squiggle import SquiggleClient

runner = CliRunner()


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "cwd"
    path.mkdir()
    return path  # conftest points user_file_folder() here


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("you@example.com", True),
        ("first.last+tips@mail.example.com.au", True),
        ("", False),
        ("you", False),
        ("you@example", False),
        ("you@@example.com", False),
        ("you@example.com other@example.com", False),
        ("https://github.com/mrda/awful", False),
    ],
)
def test_is_email(text, ok):
    assert is_email(text) is ok


def test_environment_comes_first(monkeypatch, folder):
    (folder / ".awful_user").write_text("file@example.com\n")
    monkeypatch.setenv("AWFUL_USER", "env@example.com")
    assert awful_user() == "env@example.com"


@pytest.mark.parametrize("name", [".awful_user", ".awful-user"])
@pytest.mark.parametrize(
    "content", ["file@example.com\n", "AWFUL_USER=file@example.com\n", '"file@example.com"']
)
def test_falls_back_to_a_file(folder, name, content):
    (folder / name).write_text(content)
    assert awful_user() == "file@example.com"


def test_a_bad_environment_value_falls_back_to_the_file(monkeypatch, folder):
    monkeypatch.setenv("AWFUL_USER", "not an email")
    (folder / ".awful_user").write_text("file@example.com")
    assert awful_user() == "file@example.com"


def test_nothing_sensible_is_none(monkeypatch, folder):
    monkeypatch.setenv("AWFUL_USER", "nobody")
    (folder / ".awful_user").write_text("still nobody\n")
    assert awful_user() is None
    assert user_agent() == f"awful/{awful.__version__}"


def test_user_agent_carries_the_address(monkeypatch):
    monkeypatch.setenv("AWFUL_USER", "you@example.com")
    assert user_agent() == f"awful/{awful.__version__} (you@example.com)"


def test_update_refuses_without_an_address(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(awful.cli, "_client", lambda: called.append(1))
    result = runner.invoke(app, ["--db", str(tmp_path / "awful.db"), "update"])
    assert result.exit_code == 1
    assert "awful needs your email address" in result.output
    assert "AWFUL_USER" in result.output and ".awful_user" in result.output
    assert not called  # nothing was sent


def test_update_says_when_the_variable_isnt_an_email(tmp_path, monkeypatch):
    monkeypatch.setenv("AWFUL_USER", "mrda")
    result = runner.invoke(app, ["--db", str(tmp_path / "awful.db"), "update"])
    assert result.exit_code == 1
    assert "AWFUL_USER is set, but not to an email address" in result.output


def test_update_uses_the_file(tmp_path, folder, monkeypatch):
    from conftest import squiggle_transport

    sent = []
    (folder / ".awful_user").write_text("file@example.com\n")
    monkeypatch.setattr(
        awful.cli, "_client", lambda: SquiggleClient(transport=squiggle_transport(sent))
    )
    result = runner.invoke(app, ["--db", str(tmp_path / "awful.db"), "update"])
    assert result.exit_code == 0, result.output
    assert sent[0].headers["User-Agent"].endswith("(file@example.com)")


def test_plain_awful_without_an_address_shows_stored_data(tmp_path, monkeypatch):
    from builders import ANTS, BEES, game, store

    from awful import db

    path = tmp_path / "awful.db"
    conn = db.connect(path)
    store(conn, [game(2026, 1, ANTS, BEES, 90, 60)])
    conn.commit()
    conn.close()
    monkeypatch.setattr(awful.cli, "_client", lambda: pytest.fail("must not sync"))
    result = runner.invoke(app, ["--db", str(path)], env={"COLUMNS": "100"})
    assert result.exit_code == 0, result.output
    # Plain awful never contacts Squiggle, so it doesn't need (or mention) the address.
    assert "email address" not in result.output


def test_plain_awful_with_nothing_stored_and_no_address(tmp_path):
    result = runner.invoke(app, ["--db", str(tmp_path / "awful.db")])
    assert result.exit_code == 1
    assert "No AFL data yet" in result.output and "awful update" in result.output


def test_user_file_folder_is_the_current_folder(monkeypatch, tmp_path):
    monkeypatch.undo()  # drop conftest's redirect for this one check
    monkeypatch.chdir(tmp_path)
    assert config.user_file_folder() == tmp_path


def test_an_address_that_cant_go_in_a_header_isnt_used():
    assert not is_email("josé@example.com")
