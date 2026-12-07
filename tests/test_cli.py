from typer.testing import CliRunner

from awful import __version__
from awful.cli import app

runner = CliRunner()


def test_help_lists_commands():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("update", "round", "engines"):
        assert command in result.output


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_default_runs():
    assert runner.invoke(app, []).exit_code == 0


def test_round_rejects_negative():
    assert runner.invoke(app, ["round", "-1"]).exit_code != 0
