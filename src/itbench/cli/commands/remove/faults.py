"""Remove faults command for ITBench."""

import click

from itbench.ansible import runner
from itbench.cli.options import kubeconfig_option, trial_options, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console
from itbench.run import ITBenchTrial


@click.command(name="faults", help="Remove injected faults from the cluster.")
@trial_options()
@kubeconfig_option
@verbose_option
def remove_faults(trial: ITBenchTrial, kubeconfig: str, verbose: bool) -> None:
    """Remove injected faults from the cluster and uncordon any cordoned worker nodes.

    Examples:

    \b
        itbench remove faults --kubeconfig ~/.kube/config
        itbench remove faults -v --kubeconfig ~/.kube/config
    """
    invocation = runner.trial_invocation("manage_faults.yaml", trial, tags=["remove_faults"], kubeconfig=kubeconfig)
    run_step(invocation, status="Removing faults…", failure="Fault removal", verbose=verbose)

    console.print("[bold green]Faults removed successfully.[/bold green]")
