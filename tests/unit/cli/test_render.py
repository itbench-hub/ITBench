"""Tests for the shared CLI rendering helpers."""

import json

from pathlib import Path
from unittest.mock import patch

import click
import pytest
import yaml

from click.testing import CliRunner, Result

from itbench.cli.options import format_option
from itbench.cli.render import (
    Column,
    confirm_or_cancel,
    fail,
    print_yaml,
    render_rows,
    report_written,
    write_structured,
)


def _invoke(rows: list[dict], output_format: str, **kwargs) -> Result:
    @click.command()
    @format_option
    def cmd(output_format: str) -> None:
        render_rows(
            rows,
            [Column("name", "Name"), Column("tags", "Tags")],
            title="Things",
            footer=f"{len(rows)} thing(s).",
            empty_message="[yellow]Nothing here.[/yellow]",
            output_format=output_format,
            **kwargs,
        )

    return CliRunner().invoke(cmd, ["--format", output_format])


def test_table_escapes_markup_in_cells() -> None:
    result = _invoke([{"name": "[bold]boom[/bold] [unclosed", "tags": ["a", "b"]}], "table")

    assert result.exit_code == 0
    assert "[bold]boom[/bold] [unclosed" in result.output
    assert "a, b" in result.output
    assert "1 thing(s)." in result.output


def test_table_empty_prints_message() -> None:
    result = _invoke([], "table")

    assert result.exit_code == 0
    assert "Nothing here." in result.output


def test_json_empty_is_valid_list() -> None:
    result = _invoke([], "json")

    assert result.exit_code == 0
    assert json.loads(result.output) == []


def test_json_and_yaml_keep_structure() -> None:
    rows = [{"name": "x", "tags": ["a", "b"]}]

    assert json.loads(_invoke(rows, "json").output) == rows
    assert yaml.safe_load(_invoke(rows, "yaml").output) == rows


def test_row_style_applied() -> None:
    result = _invoke([{"name": "x", "tags": []}], "table", row_style=lambda row: "dim")

    assert result.exit_code == 0
    assert "x" in result.output


def test_fail_exits_with_status_one() -> None:
    with pytest.raises(SystemExit) as excinfo:
        fail("[red]boom[/red]")

    assert excinfo.value.code == 1


def test_confirm_or_cancel_skips_prompt_with_yes() -> None:
    with patch("itbench.cli.render.questionary.confirm") as mock_confirm:
        assert confirm_or_cancel("Sure?", yes=True) is True

    mock_confirm.assert_not_called()


def test_confirm_or_cancel_fails_without_terminal() -> None:
    with (
        patch("itbench.cli.render.sys.stdin") as mock_stdin,
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
        pytest.raises(SystemExit) as excinfo,
    ):
        mock_stdin.isatty.return_value = False
        confirm_or_cancel("Sure?", yes=False)

    assert excinfo.value.code == 1
    mock_confirm.assert_not_called()


@pytest.mark.parametrize("answer", [False, None])
def test_confirm_or_cancel_returns_false_when_declined(answer: bool | None) -> None:
    with (
        patch("itbench.cli.render.sys.stdin") as mock_stdin,
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
    ):
        mock_stdin.isatty.return_value = True
        mock_confirm.return_value.ask.return_value = answer

        assert confirm_or_cancel("Sure?", yes=False) is False


def test_confirm_or_cancel_returns_true_when_accepted() -> None:
    with (
        patch("itbench.cli.render.sys.stdin") as mock_stdin,
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
    ):
        mock_stdin.isatty.return_value = True
        mock_confirm.return_value.ask.return_value = True

        assert confirm_or_cancel("Sure?", yes=False) is True


def test_write_structured_creates_the_parent_directory_and_ends_with_a_newline(tmp_path: Path) -> None:
    path = tmp_path / "a" / "b" / "out.json"

    write_structured({"key": [1, 2]}, "json", path)

    text = path.read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert json.loads(text) == {"key": [1, 2]}


def test_write_structured_writes_yaml(tmp_path: Path) -> None:
    path = tmp_path / "out.yaml"

    write_structured({"key": "value"}, "yaml", path)

    assert path.read_text(encoding="utf-8") == "key: value\n"


def test_report_written_escapes_paths_containing_brackets(capsys: pytest.CaptureFixture[str]) -> None:
    path = Path("/tmp/[special]/file.yaml")
    report_written("Configuration written", path)

    captured = capsys.readouterr().out
    assert "Configuration written → /tmp/[special]/file.yaml" in captured


def test_print_yaml_renders_indented_yaml_without_markup(capsys: pytest.CaptureFixture[str]) -> None:
    data = {"key": "[not markup]", "nested": {"list": [1, 2]}}
    print_yaml(data)

    captured = capsys.readouterr().out
    assert "  key: '[not markup]'" in captured or "  key: [not markup]" in captured
    assert "    list:" in captured
