"""Configure environment command for ITBench."""

import click

from rich.markup import escape

from itbench.cli.options import kubeconfig_option
from itbench.cli.render import console, fail
from itbench.utils.cluster import ITBenchEnvironmentCluster


@click.command(name="environment", help="Taint and label the sandbox worker nodes of an environment cluster.")
@kubeconfig_option
def configure_environment_command(kubeconfig: str) -> None:
    """Configure an environment cluster (the cluster under test) for ITBench.

    Splits the worker nodes into tool nodes and sandbox nodes and taints the sandbox nodes with
    itbench.io/sandbox=true:NoSchedule. Workloads that should run in the sandbox must tolerate it.
    Sandbox nodes are also labelled itbench.io/sandbox=true and tool nodes itbench.io/sandbox=false.
    This acts on one environment cluster; `itbench configure orchestrator` registers environment
    clusters on the orchestrator. Uses the current context of the kubeconfig.

    Examples:

    \b
        itbench configure environment --kubeconfig ~/.kube/config
    """
    with console.status("Configuring environment…"):
        try:
            ITBenchEnvironmentCluster(kubeconfig).configure_environment()
        except RuntimeError as exc:
            fail(f"[red]Environment configuration failed:[/red] {escape(str(exc))}")

    console.print("[bold green]Environment configured successfully.[/bold green]")
