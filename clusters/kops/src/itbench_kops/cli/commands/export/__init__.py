"""Export command group for itbench-kops."""

import click

from itbench_kops.cli.commands.export.environment import export_environment
from itbench_kops.cli.commands.export.orchestrator import export_orchestrator
from itbench_kops.cli.commands.export.stack import export_stack


@click.group(name="export", help="Export admin kubeconfigs of environment clusters, an orchestrator or a stack.")
def export_group() -> None: ...


export_group.add_command(export_environment)
export_group.add_command(export_orchestrator)
export_group.add_command(export_stack)
