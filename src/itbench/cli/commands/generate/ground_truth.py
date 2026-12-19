"""CLI command to derive the ground truth of a benchmark run from exported records."""

from pathlib import Path

import click

from rich.markup import escape

from itbench.cli.options import trial_options
from itbench.cli.render import console, fail, write_structured
from itbench.ground_truth import ITBenchGroundTruthGenerator, ITBenchGroundTruthGeneratorError
from itbench.library.fault import fault_library
from itbench.library.targets import targets_library
from itbench.run import ITBenchTrial
from itbench.workspace import workspace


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
    help="File to write. Defaults to ground-truth.yaml in the trial directory.",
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
    trial_workspace = workspace.runs.trial(trial)
    if not trial_workspace.directory.is_dir():
        fail(f"[red]Trial directory {escape(str(trial_workspace.directory))} does not exist.[/red]")
    try:
        ground_truth = ITBenchGroundTruthGenerator(trial_workspace.directory, fault_library, targets_library).scenario()
    except ITBenchGroundTruthGeneratorError as exc:
        fail(f"[red]{escape(str(exc))}[/red]")

    target = output_path or trial_workspace.ground_truth_file
    write_structured(ground_truth.model_dump(mode="json", by_alias=True), output_format, target)

    unfinished = ground_truth.unfinished_injections
    count = len(ground_truth.injections)
    message = f"Generated ground truth for {count} injection(s) → {escape(str(target))}"
    console.print(f"[green]{message}[/green]", soft_wrap=True)
    if unfinished:
        console.print(
            f"[yellow]{unfinished} injection(s) did not complete and have no entities or solutions. "
            "Their changes may be missing from the record.[/yellow]"
        )
