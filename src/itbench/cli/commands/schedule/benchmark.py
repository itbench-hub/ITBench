"""Schedule benchmark command for ITBench."""

import uuid

import click
import yaml

from itbench.ansible import runner
from itbench.cli.options import ScenarioParamType, UUIDParamType, kubeconfig_option, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console, err_console
from itbench.repository import repository

WORKFLOW_VARIANTS = ("full", "setup", "teardown")


def _storage_configured() -> bool:
    """Whether the S3 variables of the inventory name a bucket and an endpoint, which the benchmark needs to save data."""
    path = repository.group_vars_file("storage", "s3")
    variables = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None) or {}
    return bool(variables.get("storage_s3_bucket") and variables.get("storage_s3_endpoint"))


@click.command(name="benchmark", help="Schedule trials of a scenario on the orchestrator.")
@click.option("--scenario", type=ScenarioParamType(), required=True, metavar="ID", help="Scenario to run.")
@click.option(
    "--trials",
    type=click.IntRange(min=1),
    default=1,
    show_default=True,
    help="Number of trials. Trials are spread round-robin over the registered environments.",
)
@click.option(
    "--variant",
    type=click.Choice(WORKFLOW_VARIANTS),
    default=WORKFLOW_VARIANTS[0],
    show_default=True,
    help=(
        "Which stages of the benchmark to run. `setup` and `teardown` hand the trial directory over through S3, so "
        "schedule `teardown` with the same --run, --scenario and --trials as `setup`."
    ),
)
@click.option(
    "--run",
    "run_id",
    type=UUIDParamType(),
    default=None,
    metavar="UUID",
    help="ID of the run, which groups its trials in storage. Defaults to a new UUID on every call.",
)
@click.option(
    "--seed",
    type=click.INT,
    default=None,
    help="Seed of the random choices of the fault injections. Defaults to a new seed on every run.",
)
@kubeconfig_option
@verbose_option
def schedule_benchmark(
    scenario: int,
    trials: int,
    variant: str,
    run_id: uuid.UUID | None,
    seed: int | None,
    kubeconfig: str,
    verbose: bool,
) -> None:
    """Schedule trials of a scenario on the orchestrator cluster.

    Creates one Argo Workflow per trial from the itbench-scenario-execution WorkflowTemplate. The
    environments are the `environment-<n>-kubeconfig` Secrets registered by
    `itbench configure orchestrator`; trials are assigned to them round-robin. The command does not
    wait for the Workflows to finish.

    All trials of one run share a run ID and a fault injection seed, so their random choices match. Each
    call generates a new run ID unless `--run` is given, and a new seed unless `--seed` is given.

    Without S3 storage (`itbench generate variables s3`, then `itbench configure orchestrator`) the benchmark
    runs, but the trial directory and the exported records are not saved, as in the leaderboard.

    Examples:

    \b
        itbench schedule benchmark --scenario 5 --kubeconfig ~/.kube/config
        itbench schedule benchmark --scenario 5 --trials 3 --kubeconfig ~/.kube/config
        itbench schedule benchmark --scenario 5 --seed 1234 --kubeconfig ~/.kube/config
    """
    if not _storage_configured():
        err_console.print(
            "[yellow]No S3 bucket and endpoint are configured, so the benchmark will not save any data: "
            "nothing is synced, restored or exported.[/yellow]"
        )

    extra_vars: dict[str, str | int] = {
        "argo_run_id": str(run_id or uuid.uuid4()),
        "argo_benchmark_scenario": str(scenario),
        "argo_benchmark_trials": trials,
        "argo_benchmark_variant": variant,
    }
    if seed is not None:
        extra_vars["argo_benchmark_fault_injection_seed"] = seed

    invocation = runner.orchestrator_invocation(
        "manage_orchestrator.yaml", extra_vars=extra_vars, tags=["schedule"], kubeconfig=kubeconfig
    )
    run_step(invocation, status="Scheduling benchmark…", failure="Benchmark scheduling", verbose=verbose)

    console.print(f"[bold green]Scheduled {trials} trial(s) of scenario {scenario}.[/bold green]")
