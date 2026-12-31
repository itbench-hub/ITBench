"""Inject faults command for ITBench."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import click

from rich.markup import escape

from itbench.cli.options import kubeconfig_option, load_scenario, trial_options, verbose_option
from itbench.cli.render import console, err_console, fail
from itbench.injection import (
    ITBenchFaultGroup,
    ITBenchInjectionOutcome,
    ITBenchInjectionResult,
    ITBenchInjectionSession,
)
from itbench.library.base import ITBenchLibraryError
from itbench.library.scenario import scenario_library
from itbench.run import ITBenchTrial


def _inject_group(
    session: ITBenchInjectionSession, group: int, variables: dict[str, Any], seed: str | None = None
) -> ITBenchInjectionResult:
    """Run one fault group, returning how it ended instead of raising so groups can run side by side."""
    return ITBenchFaultGroup(session, group, variables, seed=seed).run()


@click.command(name="faults", help="Inject all faults of a scenario into the cluster.")
@trial_options(scenario_required=True)
@kubeconfig_option
@click.option(
    "--seed",
    envvar="ITBENCH_FAULT_INJECTION_SEED",
    help="Random seed for repeatable fault injections.",
)
@verbose_option
def inject_faults(trial: ITBenchTrial, kubeconfig: str, seed: str | None, verbose: bool) -> None:
    """Inject all faults of a scenario into the cluster.

    The fault groups of the scenario are injected concurrently, because the pre and post injection
    waiters of one group can block while another group is being injected. Within a group, each waiter
    runs as its own playbook run, and the first one that fails stops the group. Ctrl-C cancels the
    waiters that run and leaves their record ``started``.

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
    session = ITBenchInjectionSession(trial=trial, kubeconfig=kubeconfig, verbose=verbose)
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        futures = [
            pool.submit(_inject_group, session, index, variables, seed) for index, variables in enumerate(groups)
        ]
        try:
            results = [future.result() for future in futures]
        except KeyboardInterrupt:
            # ansible_runner handles Ctrl-C on the main thread only, so the groups are told through the session.
            session.cancel.set()
            results = [future.result() for future in futures]

    failed = [
        (index, result) for index, result in enumerate(results) if result.outcome is ITBenchInjectionOutcome.Failed
    ]
    for index, result in failed:
        if result.error is not None:
            if result.error.output:
                err_console.print(result.error.output, markup=False, highlight=False, soft_wrap=True)
            err_console.print(
                f"[red]Fault group {index} failed in {escape(result.description)}:[/red] {escape(str(result.error))}"
            )
    if failed:
        raise SystemExit(1)
    if session.cancelled or any(result.outcome is ITBenchInjectionOutcome.Canceled for result in results):
        err_console.print("[yellow]Fault injection was interrupted.[/yellow]")
        raise SystemExit(130)

    console.print("[bold green]Faults injected successfully.[/bold green]")
