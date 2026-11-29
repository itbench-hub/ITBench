"""Delete environment command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="environment")
def delete_environment() -> None:
    """Delete the environment cluster, including its VPC.

    Examples:

    \b
        itbench-kops delete environment
    """
    execute(Runner.delete, Target.ENVIRONMENT_CLUSTER)
