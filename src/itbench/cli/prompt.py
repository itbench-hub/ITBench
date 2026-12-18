"""Interactive prompt helpers shared by the CLI commands."""

import sys

from typing import Any

import click
import questionary

from itbench.cli.render import fail


def ask(question: questionary.Question | questionary.Form) -> Any:
    """Ask *question* and return the answer. Abort the command when the user cancels (Ctrl-C)."""
    answer = question.ask()
    if answer is None:
        raise click.Abort()
    return answer


def require_terminal() -> None:
    """Fail the command when its input is not an interactive terminal."""
    if not sys.stdin.isatty():
        fail("[red]Input is not interactive. This command must be run in a terminal.[/red]")
