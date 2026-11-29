"""Delete stack command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="stack")
def delete_stack() -> None:
    """Delete the orchestrator and ITBENCH_CLUSTER_ENVIRONMENTS environment clusters, in parallel, with their VPCs.

    Examples:

    \b
        itbench-kops delete stack
        ITBENCH_CLUSTER_ENVIRONMENTS=2 itbench-kops delete stack
    """
    execute(Runner.delete, Target.ENVIRONMENT_ORCHESTRATOR_STACK)
