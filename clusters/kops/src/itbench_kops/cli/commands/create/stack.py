"""Create stack command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="stack")
def create_stack() -> None:
    """Create an orchestrator and ITBENCH_CLUSTER_ENVIRONMENTS environment clusters, in parallel.

    The clusters are validated and their kubeconfigs exported. The environment clusters are then configured.

    Examples:

    \b
        itbench-kops create stack
        ITBENCH_CLUSTER_ENVIRONMENTS=2 itbench-kops create stack
    """
    execute(Runner.create, Target.ENVIRONMENT_ORCHESTRATOR_STACK)
