"""List scenarios sub-command for ITBench."""

from typing import Any

import click

from itbench.cli.options import format_option
from itbench.cli.render import Column, render_rows, warn_skipped_scenario
from itbench.library.scenario import scenario_library

_COLUMNS = [
    Column("id", "ID", style="cyan", no_wrap=True),
    Column("domains", "Domains", style="dim"),
    Column("applications", "Applications", style="dim"),
    Column("faults", "Faults", style="dim"),
]


@click.command(name="scenarios", help="List all benchmark scenarios.")
@format_option
def list_scenarios(output_format: str) -> None:
    """List all benchmark scenarios."""
    rows: list[dict[str, Any]] = [
        scenario.summary() for scenario in scenario_library.scenarios(on_error=warn_skipped_scenario)
    ]

    render_rows(
        rows,
        _COLUMNS,
        title="Scenarios",
        footer=f"{len(rows)} scenario(s) found.",
        empty_message="[yellow]No scenarios found.[/yellow]",
        output_format=output_format,
    )
