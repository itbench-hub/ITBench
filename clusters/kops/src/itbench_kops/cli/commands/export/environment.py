"""Export environment command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="environment")
def export_environment() -> None:
    """Export the admin kubeconfig of the environment cluster to clusters/kops/kubeconfigs.

    Examples:

    \b
        itbench-kops export environment
    """
    execute(Runner.export, Target.ENVIRONMENT_CLUSTER)
