"""Command-line interface for awful."""

from typing import Annotated

import typer
from rich.console import Console

from awful import __version__

app = typer.Typer(
    name="awful",
    help="Predict Australian Football League (AFL) game results.",
    no_args_is_help=False,
    add_completion=False,
    rich_markup_mode="rich",
)
console = Console()


def _not_yet(feature: str) -> None:
    console.print(f"[bold]{feature}[/bold] [dim]— coming soon.[/dim]")


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"awful {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            help="Show the version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Show the current round and each engine's predictions."""
    if ctx.invoked_subcommand is None:
        _not_yet("Current round")


@app.command()
def update() -> None:
    """Fetch new fixture and results data."""
    _not_yet("Update")


@app.command("round")
def round_(
    number: Annotated[int, typer.Argument(help="Round number (0 = Opening Round).", min=0)],
) -> None:
    """Show a given round and its predictions."""
    _not_yet(f"Round {number}")


@app.command()
def engines() -> None:
    """Show each prediction engine's historical results."""
    _not_yet("Engine results")
