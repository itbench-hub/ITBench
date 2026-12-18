"""Deploy orchestrator command for ITBench."""

import click

from itbench.ansible import runner
from itbench.cli.options import kubeconfig_option, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console


@click.command(name="orchestrator", help="Deploy the Argo orchestration stack onto the cluster.")
@kubeconfig_option
@verbose_option
def deploy_orchestrator(kubeconfig: str, verbose: bool) -> None:
    """Deploy the Argo orchestration stack (Argo Workflows and Argo Events) onto the cluster.

    Examples:

    \b
        itbench deploy orchestrator --kubeconfig ~/.kube/config
        itbench deploy orchestrator -v --kubeconfig ~/.kube/config
    """
    invocation = runner.orchestrator_invocation("manage_orchestrator.yaml", tags=["install"], kubeconfig=kubeconfig)
    run_step(invocation, status="Deploying orchestrator…", failure="Orchestrator deploy", verbose=verbose)

    console.print("[green]Orchestrator deployed successfully.[/green]")
