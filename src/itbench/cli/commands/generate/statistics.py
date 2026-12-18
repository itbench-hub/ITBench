"""CLI command to generate a usage statistics report for the ITBench library."""

from pathlib import Path

import click

from itbench.cli.render import emit_structured, report_written, warn_skipped_scenario, write_structured
from itbench.library.application import application_library
from itbench.library.fault import fault_library
from itbench.library.scenario import scenario_library
from itbench.library.waiter import waiter_collection
from itbench.statistics import ITBenchLibraryStatistics


@click.command(
    name="statistics",
    help="Print a library usage report (faults, applications, waiters, domains), or write it to a file.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["yaml", "json"]),
    default="yaml",
    show_default=True,
    help="Format of the report.",
)
@click.option(
    "--output",
    "output_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Write the report to this file instead of printing it.",
)
def generate_statistics_command(output_format: str, output_path: Path | None) -> None:
    """Print a statistics report for the whole library, or write it to --output."""
    statistics = ITBenchLibraryStatistics(
        fault_library,
        application_library,
        waiter_collection,
        scenario_library.scenarios(on_error=warn_skipped_scenario),
    )
    report = statistics.report()

    if output_path is None:
        emit_structured(report, output_format)
        return

    write_structured(report, output_format, output_path)
    report_written("Generated statistics", output_path)
