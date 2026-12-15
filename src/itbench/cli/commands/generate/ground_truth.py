"""CLI command to derive the ground truth of a benchmark run from exported records."""

from pathlib import Path

import click

from rich.markup import escape

from itbench.cli.options import trial_options
from itbench.cli.render import console, dump_structured, fail
from itbench.run import ITBenchTrial
from itbench.utils.ground_truth import GroundTruthError, derive_ground_truth
from itbench.workspace import workspace

DEFAULT_OUTPUT_NAME = "ground-truth.yaml"


@click.command(
    name="ground-truth",
    help=(
        "Derive the ground truth of a trial from the injection records `itbench inject faults` wrote and the "
        "Kubernetes topology `itbench export records` wrote, both to the trial directory. "
        "Reads files only and never contacts a cluster."
    ),
)
@trial_options()
@click.option(
    "--output",
    "output_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help=f"File to write. Defaults to {DEFAULT_OUTPUT_NAME} in the trial directory.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["yaml", "json"]),
    default="yaml",
    show_default=True,
    help="Format of the file.",
)
def generate_ground_truth_command(trial: ITBenchTrial, output_path: Path | None, output_format: str) -> None:
    """Write one ground truth file for the trial."""
    directory = workspace.runs.trial(trial).directory
    if not directory.is_dir():
        fail(f"[red]Trial directory {escape(str(directory))} does not exist.[/red]")
    try:
        ground_truth = derive_ground_truth(directory)
    except GroundTruthError as exc:
        fail(f"[red]{escape(str(exc))}[/red]")

    target = output_path or directory / DEFAULT_OUTPUT_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        dump_structured(ground_truth.model_dump(mode="json", by_alias=True), output_format) + "\n", encoding="utf-8"
    )

    unfinished = sum(1 for injection in ground_truth.injections if not injection.finished)
    count = len(ground_truth.injections)
    message = f"Generated ground truth for {count} injection(s) → {escape(str(target))}"
    console.print(f"[green]{message}[/green]", soft_wrap=True)
    if unfinished:
        console.print(
            f"[yellow]{unfinished} injection(s) did not complete and have no entities or solutions. "
            "Their changes may be missing from the record.[/yellow]"
        )
