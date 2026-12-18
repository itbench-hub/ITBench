"""Tests for the shared CLI prompt helpers."""

import io

from unittest.mock import MagicMock

import click
import pytest

from click.testing import CliRunner

from itbench.cli.prompt import ask, require_terminal


def test_ask_returns_the_answer() -> None:
    assert ask(MagicMock(ask=MagicMock(return_value="answer"))) == "answer"


@pytest.mark.parametrize("answer", ["", False, [], 0])
def test_ask_returns_falsy_answers(answer: object) -> None:
    assert ask(MagicMock(ask=MagicMock(return_value=answer))) == answer


def test_ask_aborts_when_the_user_cancels() -> None:
    with pytest.raises(click.Abort):
        ask(MagicMock(ask=MagicMock(return_value=None)))


@click.command()
def _command() -> None:
    require_terminal()
    click.echo("ran")


def test_require_terminal_fails_without_a_terminal() -> None:
    result = CliRunner().invoke(_command, [])

    assert result.exit_code == 1
    assert "Input is not interactive. This command must be run in a terminal." in result.output


def test_require_terminal_passes_with_a_terminal(terminal_input: io.BytesIO) -> None:
    result = CliRunner().invoke(_command, [], input=terminal_input)

    assert result.exit_code == 0
    assert "ran" in result.output
