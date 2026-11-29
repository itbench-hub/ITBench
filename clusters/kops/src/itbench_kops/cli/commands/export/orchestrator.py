"""Export orchestrator command for itbench-kops."""

import click

from itbench_kops.cli.execute import execute
from itbench_kops.deployment import Target
from itbench_kops.runner import Runner


@click.command(name="orchestrator")
def export_orchestrator() -> None:
    """Export the admin kubeconfig of the orchestrator cluster to clusters/kops/kubeconfigs.

    Examples:

    \b
        itbench-kops export orchestrator
    """
    execute(Runner.export, Target.ORCHESTRATOR_CLUSTER)
