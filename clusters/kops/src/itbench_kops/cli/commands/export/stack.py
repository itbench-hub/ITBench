"""Export stack command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="stack")
def export_stack() -> None:
    """Export the admin kubeconfigs of the orchestrator and every environment cluster to clusters/kops/kubeconfigs.

    Examples:

    \b
        itbench-kops export stack
    """
    execute(Runner.export, Target.ENVIRONMENT_ORCHESTRATOR_STACK)
