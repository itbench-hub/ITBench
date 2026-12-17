"""Undeploy environment command for ITBench."""

import click

from itbench.ansible import runner
from itbench.cli.options import kubeconfig_option, trial_options, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import confirm_or_cancel, console
from itbench.run import ITBenchTrial

_STEPS = (
    ("environment_application_management_enabled", "Undeploying applications…"),
    ("environment_agent_management_enabled", "Undeploying agents…"),
    ("environment_recorder_management_enabled", "Undeploying recorders…"),
    ("environment_tool_management_enabled", "Undeploying tools…"),
)


@click.command(name="environment", help="Undeploy the benchmark environment stack from the cluster.")
@trial_options()
@kubeconfig_option
@click.option(
    "--only",
    type=click.Choice(["applications"]),
    default=None,
    help="Remove only the applications and leave the agents and tools deployed.",
)
@verbose_option
@click.option(
    "-y", "--yes", is_flag=True, default=False, help="Skip confirmation prompt and proceed with undeployment."
)
def undeploy_environment(trial: ITBenchTrial, kubeconfig: str, only: str | None, verbose: bool, yes: bool) -> None:
    """Undeploy the benchmark environment stack (applications, agents and tools) from the cluster.

    Applications are always removed first. The agents (their access controls, admission policies and
    MCP servers) and the tools (and the recorders that run with them) cannot be removed on their own,
    so they are only removed, agents first, when `--only` is not given.

    Examples:

    \b
        itbench undeploy environment --kubeconfig ~/.kube/config
        itbench undeploy environment -y --kubeconfig ~/.kube/config
        itbench undeploy environment --only applications --kubeconfig ~/.kube/config
    """
    tools_enabled = only is None
    target = "the environment" if tools_enabled else "the environment applications"

    if not confirm_or_cancel(f"Are you sure you want to undeploy {target}?", yes, cancelled="Undeployment cancelled."):
        return

    for variable, status in _STEPS if tools_enabled else _STEPS[:1]:
        invocation = runner.trial_invocation(
            "manage_environment.yaml", trial, extra_vars={variable: True}, tags=["uninstall"], kubeconfig=kubeconfig
        )
        run_step(invocation, status=status, failure="Environment undeploy", verbose=verbose)

    console.print("[bold green]Environment undeployed successfully.[/bold green]")
