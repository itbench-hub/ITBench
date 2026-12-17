"""Configure orchestrator command for ITBench."""

import click

from itbench.ansible import runner
from itbench.cli.options import kubeconfig_option, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console


@click.command(name="orchestrator", help="Configure the orchestrator cluster to run benchmarks.")
@kubeconfig_option
@verbose_option
def configure_orchestrator_command(kubeconfig: str, verbose: bool) -> None:
    """Configure the orchestrator cluster (the cluster that runs Argo Workflows) for ITBench.

    Registers the environment clusters listed in the `stack.environments.kubeconfigs` group variable as
    `environment-<n>-kubeconfig` Secrets, stores the S3 credentials created by
    `itbench generate variables aws`, and applies the `itbench-scenario-execution` WorkflowTemplate.
    Run `itbench deploy orchestrator` first.

    Examples:

    \b
        itbench configure orchestrator --kubeconfig ~/.kube/config
        itbench configure orchestrator -v --kubeconfig ~/.kube/config
    """
    invocation = runner.orchestrator_invocation("manage_orchestrator.yaml", tags=["configure"], kubeconfig=kubeconfig)
    run_step(invocation, status="Configuring orchestrator…", failure="Orchestrator configuration", verbose=verbose)

    # TODO: Generate bearer token for login credentials
    #       echo "Bearer $(kubectl create token argo-workflows-server -n argo-workflows)"

    console.print("[bold green]Orchestrator configured successfully.[/bold green]")
