"""Inject faults command for ITBench."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import click

from rich.markup import escape

from itbench.ansible import AnsibleRunnerInvocationError, runner
from itbench.cli.options import kubeconfig_option, load_scenario, trial_options, verbose_option
from itbench.cli.render import console, err_console, fail
from itbench.library.base import ITBenchLibraryError
from itbench.library.scenario import scenario_library
from itbench.run import ITBenchTrial


def _inject_group(
    extra_vars: dict[str, Any], kubeconfig: str, verbose: bool, trial: ITBenchTrial
) -> AnsibleRunnerInvocationError | None:
    """Inject one fault group, returning the error instead of raising it so groups can run side by side."""
    invocation = runner.trial_invocation(
        "manage_faults.yaml",
        trial,
        extra_vars=extra_vars,
        tags=["inject_faults"],
        kubeconfig=kubeconfig,
    )
    try:
        invocation.run(verbose=verbose)
    except AnsibleRunnerInvocationError as exc:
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
    try:
        groups = scenario_library.fault_groups(load_scenario(scenario_id))
    except ITBenchLibraryError as exc:
        fail(f"[red]{escape(str(exc))}[/red]")
    if not groups:
        # A scenario without faults is valid, for example a FinOps scenario that only observes.
        console.print(f"[dim]Scenario {scenario_id} does not define any faults, so there is nothing to inject.[/dim]")
        return

    console.print(f"[dim]Injecting {len(groups)} fault group(s)…[/dim]")
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        futures = [pool.submit(_inject_group, extra_vars, kubeconfig, verbose, trial) for extra_vars in groups]
        errors = [future.result() for future in futures]

    failed = [(index, exc) for index, exc in enumerate(errors) if exc is not None]
    for index, exc in failed:
        if exc.output:
            err_console.print(exc.output, markup=False, highlight=False, soft_wrap=True)
        err_console.print(f"[red]Fault group {index} failed:[/red] {escape(str(exc))}")
    if failed:
        raise SystemExit(1)

    console.print("[bold green]Faults injected successfully.[/bold green]")
