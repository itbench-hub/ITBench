"""Delete orchestrator command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="orchestrator")
def delete_orchestrator() -> None:
    """Delete the orchestrator cluster, including its VPC.

    Examples:

    \b
        itbench-kops delete orchestrator
    """
    execute(Runner.delete, Target.ORCHESTRATOR_CLUSTER)
