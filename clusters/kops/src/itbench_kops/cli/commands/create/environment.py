"""Create environment command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="environment")
def create_environment() -> None:
    """Create one environment cluster, wait for it to validate, export its kubeconfig and configure it.

    Examples:

    \b
        itbench-kops create environment
    """
    execute(Runner.create, Target.ENVIRONMENT_CLUSTER)
