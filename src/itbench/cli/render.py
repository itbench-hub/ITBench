"""Shared output helpers for ITBench CLI commands.

Commands build plain row dictionaries once and hand them to :func:`render_rows`, which
renders either a Rich table or machine-readable JSON / YAML. Command line options live in
:mod:`itbench.cli.options`.
"""

import difflib
import json
import sys
import textwrap

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import click
import questionary
import yaml

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table

console = Console()
err_console = Console(stderr=True)


@dataclass(frozen=True)
class Column:
    """A table column backed by ``row[key]``.

    By default the value is escaped and lists are comma-joined. Supply *cell* to build
    custom Rich markup (the callable is responsible for escaping any untrusted text).
    """

    key: str
    header: str
    style: str | None = None
    no_wrap: bool = False
    cell: Callable[[Mapping[str, Any]], str] | None = None


def _plain(value: object) -> str:
    """Convert a row value to an escaped string safe to use as a Rich table cell."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return escape(", ".join(str(v) for v in value))
    return escape(str(value))


def dump_structured(data: object, output_format: str) -> str:
    """Serialise *data* as a JSON or YAML string."""
    normalised = json.loads(json.dumps(data, default=str))
    if output_format == "json":
        return json.dumps(normalised, indent=2)
    return yaml.safe_dump(normalised, sort_keys=False, default_flow_style=False).rstrip()


def emit_structured(data: object, output_format: str) -> None:
    """Print *data* as JSON or YAML to stdout without any Rich wrapping."""
    click.echo(dump_structured(data, output_format))


def write_structured(data: object, output_format: str, path: Path) -> None:
    """Write *data* as JSON or YAML to *path*, creating its parent directory, with a trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_structured(data, output_format) + "\n", encoding="utf-8")


def report_written(subject: str, path: Path | str) -> None:
    """Report that *subject* was written to *path*, with *path* escaped."""
    console.print(f"[green]{escape(subject)} → {escape(str(path))}[/green]", soft_wrap=True)


def print_yaml(data: object) -> None:
    """Print *data* as an indented YAML block without Rich markup interpretation."""
    text = yaml.safe_dump(data, sort_keys=False, default_flow_style=False).rstrip()
    console.print(textwrap.indent(text, "  "), markup=False, highlight=False, soft_wrap=True)


def warn_skipped_scenario(scenario_id: int, exc: Exception) -> None:
    """Report on stderr that a scenario was skipped; suitable as ``scenario_library.scenarios(on_error=...)``."""
    err_console.print(f"[yellow]Skipped scenario {scenario_id}: {escape(str(exc))}[/yellow]")


def fail(message: str) -> NoReturn:
    """Report *message* on stderr and exit with status 1. The message is printed as Rich markup."""
    err_console.print(message)
    raise SystemExit(1)


def confirm_or_cancel(prompt: str, yes: bool, *, cancelled: str = "Cancelled.") -> bool:
    """Ask the user to confirm a destructive action; return whether to proceed.

    Returns ``True`` straight away when *yes* is set. Without a terminal there is nobody to ask, so
    the command fails with a hint to pass ``--yes`` instead of hanging. Declining (or Ctrl-C) prints
    *cancelled* and returns ``False``.
    """
    if yes:
        return True
    if not sys.stdin.isatty():
        fail("[red]Confirmation required but input is not interactive. Pass --yes to proceed.[/red]")
    if not questionary.confirm(prompt, default=False).ask():
        console.print(f"[dim]{escape(cancelled)}[/dim]")
        return False
    return True


def exit_not_found(kind: str, key: str, known: Iterable[str], list_command: str) -> NoReturn:
    """Report an unknown identifier on stderr, suggest close matches, and exit with status 1."""
    err_console.print(f"[red]{escape(kind)} '[bold]{escape(key)}[/bold]' not found.[/red]")
    matches = difflib.get_close_matches(key, list(known), n=3)
    if matches:
        err_console.print(f"[dim]Did you mean: {escape(', '.join(matches))}?[/dim]")
    err_console.print(f"[dim]Run `{list_command}` to see what is available.[/dim]")
    raise SystemExit(1)


def render_rows(
    rows: Sequence[Mapping[str, Any]],
    columns: Sequence[Column],
    *,
    title: str,
    footer: str,
    empty_message: str,
    output_format: str = "table",
    row_style: Callable[[Mapping[str, Any]], str | None] | None = None,
) -> None:
    """Render *rows* as a table, JSON or YAML.

    Structured formats always print the full list (``[]`` when empty) so output stays
    parseable; the table format prints *empty_message* instead of an empty table.
    """
    if output_format != "table":
        emit_structured(list(rows), output_format)
        return

    if not rows:
        console.print(empty_message)
        return

    table = Table(title=title, box=box.SIMPLE_HEAVY, header_style="bold")
    for column in columns:
        table.add_column(column.header, style=column.style, no_wrap=column.no_wrap)

    for row in rows:
        cells = [column.cell(row) if column.cell else _plain(row.get(column.key)) for column in columns]
        table.add_row(*cells, style=row_style(row) if row_style else None)

    console.print(table)
    console.print(f"[dim]{footer}[/dim]")
