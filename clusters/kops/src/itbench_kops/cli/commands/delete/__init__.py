"""Delete command group for itbench-kops."""

import click

from itbench_kops.cli.commands.delete.environment import delete_environment
from itbench_kops.cli.commands.delete.orchestrator import delete_orchestrator
from itbench_kops.cli.commands.delete.stack import delete_stack


@click.group(name="delete", help="Delete environment clusters, an orchestrator cluster or a whole stack from AWS.")
def delete_group() -> None: ...


delete_group.add_command(delete_environment)
delete_group.add_command(delete_orchestrator)
delete_group.add_command(delete_stack)
