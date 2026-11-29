"""Create orchestrator command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="orchestrator")
def create_orchestrator() -> None:
    """Create the orchestrator cluster, wait for it to validate and export its kubeconfig.

    Examples:

    \b
        itbench-kops create orchestrator
    """
    execute(Runner.create, Target.ORCHESTRATOR_CLUSTER)
