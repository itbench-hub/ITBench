"""Remove faults command for ITBench."""

import click

from itbench.cli.options import kubeconfig_option, trial_options, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console
from itbench.run import ITBenchTrial
from itbench.utils.runner import create_invocation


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
    extra_vars: dict = {}

    invocation_id, extra_vars_file = create_invocation(extra_vars, trial)
    console.print(f"[dim]Extra variables written to {extra_vars_file}[/dim]", soft_wrap=True)

    run_step(
        playbook="manage_faults.yaml",
        extra_vars=extra_vars,
        tags=["remove_faults"],
        status="Removing faults…",
        failure="Fault removal",
        verbose=verbose,
        invocation_id=invocation_id,
        kubeconfig=kubeconfig,
        trial=trial,
    )

    console.print("[bold green]Faults removed successfully.[/bold green]")
