"""Create command group for itbench-kops."""

import click

from itbench_kops.cli.commands.create.environment import create_environment
from itbench_kops.cli.commands.create.orchestrator import create_orchestrator
from itbench_kops.cli.commands.create.stack import create_stack


@click.group(name="create", help="Create environment clusters, an orchestrator cluster or a whole stack on AWS.")
def create_group() -> None: ...


create_group.add_command(create_environment)
create_group.add_command(create_orchestrator)
create_group.add_command(create_stack)
