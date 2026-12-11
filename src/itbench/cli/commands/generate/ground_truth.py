"""CLI command to derive the ground truth of a benchmark run from exported records."""

from datetime import timedelta
from pathlib import Path

import click

from rich.markup import escape

from itbench.cli.render import console, dump_structured, fail
from itbench.utils.ground_truth import GroundTruthError, derive_ground_truth

DEFAULT_OUTPUT_NAME = "ground-truth.yaml"


@click.command(
    name="ground-truth",
    help=(
        "Derive the ground truth of a run from the injection records and Kubernetes topology that "
        "`itbench export records` wrote to a local directory. Reads files only and never contacts a cluster."
    ),
)
@click.option(
    "--records",
    "records_path",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Export root, the directory `itbench export records` wrote to.",
)
@click.option(
    "--output",
    "output_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help=f"File to write. Defaults to {DEFAULT_OUTPUT_NAME} in the export root.",
)
@click.option(
    "--buffer",
    "buffer_seconds",
    type=click.FloatRange(min=0),
    default=30,
    show_default=True,
    help="Seconds added to the last update of an injection record to find the end of its fault window.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["yaml", "json"]),
    default="yaml",
    show_default=True,
    help="Format of the file.",
)
def generate_ground_truth_command(
    records_path: Path, output_path: Path | None, buffer_seconds: float, output_format: str
) -> None:
    """Write one ground truth file for the run exported under --records."""
    try:
        ground_truth = derive_ground_truth(records_path, timedelta(seconds=buffer_seconds))
    except GroundTruthError as exc:
        fail(f"[red]{escape(str(exc))}[/red]")

    target = output_path or records_path / DEFAULT_OUTPUT_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        dump_structured(ground_truth.model_dump(mode="json", by_alias=True), output_format) + "\n", encoding="utf-8"
    )

    unfinished = sum(1 for injection in ground_truth.injections if not injection.finished)
    count = len(ground_truth.injections)
    message = f"Generated ground truth for {count} injection(s) → {escape(str(target))}"
    console.print(f"[green]{message}[/green]", soft_wrap=True)
    if unfinished:
        console.print(f"[yellow]{unfinished} injection(s) did not finish and have no entities.[/yellow]")
