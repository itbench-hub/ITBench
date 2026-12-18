"""List faults sub-command for ITBench."""

from collections.abc import Mapping
from typing import Any

import click

from rich.markup import escape

from itbench.cli.commands.list._usage import USAGE_COLUMN, add_usage, usage_option
from itbench.cli.options import format_option
from itbench.cli.render import Column, render_rows
from itbench.library.fault import fault_library
from itbench.statistics import ITBenchUsageSubject


def _status_cell(row: Mapping[str, Any]) -> str:
    if row["status"] != "retired":
        return "[green]active[/green]"
    reason = row["retired_reason"]
    return f"retired — {escape(reason)}" if reason else "retired"


_COLUMNS = [
    Column("slug", "Slug", no_wrap=True),
    Column("name", "Name"),
    Column("platform", "Platform"),
    Column("tags", "Tags"),
    Column("alerts", "Alerts"),
    Column("status", "Status", cell=_status_cell),
]


@click.command(name="faults", help="List all available faults with optional filtering.")
@click.option("--tag", default=None, help="Filter by tag (e.g. Networking, Deployment).")
@click.option("--platform", default=None, help="Filter by platform (e.g. Kubernetes, OpenShift).")
@usage_option
@format_option
def list_faults(tag: str | None, platform: str | None, show_usage: bool, output_format: str) -> None:
    """List all available faults."""
    rows: list[dict[str, Any]] = []
    for slug, fault in sorted(fault_library.items()):
        if platform and fault.platform.lower() != platform.lower():
            continue
        if tag and tag not in fault.tags:
            continue
        rows.append(
            {
                "slug": slug,
                "name": fault.name,
                "platform": fault.platform,
                "tags": list(fault.tags),
                "alerts": fault.alert_names,
                "status": "retired" if fault.is_retired else "active",
                "retired_reason": fault.retired_reason,
            }
        )
    if show_usage:
        add_usage(rows, "slug", ITBenchUsageSubject.FAULTS)

    render_rows(
        rows,
        [*_COLUMNS, USAGE_COLUMN] if show_usage else _COLUMNS,
        title="Faults",
        footer=f"{len(rows)} fault(s) found.",
        empty_message="[yellow]No faults matched the given filters.[/yellow]",
        output_format=output_format,
        row_style=lambda row: "dim" if row["status"] == "retired" else None,
    )
