"""Export records command for ITBench."""

import click

from itbench.cli.options import kubeconfig_option, trial_options, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console
from itbench.run import ITBenchTrial
from itbench.utils.runner import create_invocation


@click.command(name="records", help="Export the recorded telemetry data to storage.")
@trial_options()
@kubeconfig_option
@verbose_option
def export_records(trial: ITBenchTrial, kubeconfig: str, verbose: bool) -> None:
    """Export the data collected by the recorders into the trial directory, and to S3 when it is configured.

    The records are copied to `~/.itbench/runs/<run>/<scenario>/<trial>/`. S3 storage is
    configured with the ITBENCH_S3_BUCKET, ITBENCH_S3_DIRECTORY, ITBENCH_S3_ENDPOINT,
    ITBENCH_S3_USERNAME and ITBENCH_S3_PASSWORD environment variables. These are read by the
    playbook directly, so credentials are never written to disk by this command.

    Examples:

    \b
        itbench export records --kubeconfig ~/.kube/config
        itbench export records -v --scenario 5 --trial 2 --kubeconfig ~/.kube/config
    """
    extra_vars = {
        "environment_tool_management_enabled": False,
        "environment_application_management_enabled": False,
        "environment_recorder_management_enabled": True,
    }

    invocation_id, extra_vars_file = create_invocation(extra_vars, trial)
    console.print(f"[dim]Extra variables written to {extra_vars_file}[/dim]", soft_wrap=True)

    run_step(
        playbook="manage_environment.yaml",
        extra_vars=extra_vars,
        tags=["export"],
        status="Exporting records…",
        failure="Record export",
        verbose=verbose,
        invocation_id=invocation_id,
        kubeconfig=kubeconfig,
        trial=trial,
    )

    console.print("[bold green]Records exported successfully.[/bold green]")
