"""Inject faults command for ITBench."""

from concurrent.futures import ThreadPoolExecutor

import click
import yaml

from rich.markup import escape

from itbench.ansible import AnsiblePlaybookError, runner
from itbench.cli.options import kubeconfig_option, trial_options, verbose_option
from itbench.cli.render import console, err_console, fail
from itbench.repository import repository
from itbench.run import ITBenchTrial


def _fault_groups(scenario_id: int) -> list[dict]:
    """Return the fault groups of the scenario, exiting if the scenario file is missing."""
    scenario_path = repository.scenario_file(scenario_id)
    if scenario_path is None:
        fail(f"[red]Scenario {scenario_id} has no scenario.yaml in {escape(str(repository.scenarios))}[/red]")

    data = yaml.safe_load(scenario_path.read_text(encoding="utf-8")) or {}
    return data.get("faults") or []


def _group_extra_vars(group: dict, index: int) -> dict:
    """Build the playbook extra variables for the fault group at position `index` in a scenario."""
    wait_for = group.get("waitFor") or {}
    return {
        "injection_group": index,
        "injection_tasks": group.get("injections") or [],
        "pre_injection_tasks": wait_for.get("preInjection") or [],
        "post_injection_tasks": wait_for.get("postInjection") or [],
    }


def _inject_group(
    group: dict, index: int, kubeconfig: str, verbose: bool, trial: ITBenchTrial
) -> AnsiblePlaybookError | None:
    """Inject one fault group, returning the error instead of raising it so groups can run side by side."""
    invocation = runner.trial_invocation(
        "manage_faults.yaml",
        trial,
        extra_vars=_group_extra_vars(group, index),
        tags=["inject_faults"],
        kubeconfig=kubeconfig,
    )
    try:
        invocation.run(verbose=verbose)
    except AnsiblePlaybookError as exc:
        return exc
    return None


@click.command(name="faults", help="Inject all faults of a scenario into the cluster.")
@trial_options(scenario_required=True)
@kubeconfig_option
@verbose_option
def inject_faults(trial: ITBenchTrial, kubeconfig: str, verbose: bool) -> None:
    """Inject all faults of a scenario into the cluster.

    The fault groups of the scenario are injected concurrently, because the pre and post injection
    waiters of one group can block while another group is being injected.

    Examples:

    \b
        itbench inject faults --scenario 5 --kubeconfig ~/.kube/config
        itbench inject faults -v --scenario 5 --kubeconfig ~/.kube/config
    """
    scenario_id = trial.run.scenario
    groups = _fault_groups(scenario_id)
    if not groups:
        # A scenario without faults is valid, for example a FinOps scenario that only observes.
        console.print(f"[dim]Scenario {scenario_id} does not define any faults, so there is nothing to inject.[/dim]")
        return

    console.print(f"[dim]Injecting {len(groups)} fault group(s)…[/dim]")
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        futures = [
            pool.submit(_inject_group, group, index, kubeconfig, verbose, trial) for index, group in enumerate(groups)
        ]
        errors = [future.result() for future in futures]

    failed = [(index, exc) for index, exc in enumerate(errors) if exc is not None]
    for index, exc in failed:
        if exc.output:
            err_console.print(exc.output, markup=False, highlight=False, soft_wrap=True)
        err_console.print(f"[red]Fault group {index} failed:[/red] {escape(str(exc))}")
    if failed:
        raise SystemExit(1)

    console.print("[bold green]Faults injected successfully.[/bold green]")
