"""Remove command group for ITBench."""

import click

from itbench.cli.commands.remove.faults import remove_faults


@click.group(name="remove", help="Remove injected faults from the cluster.")
def remove_group() -> None: ...


remove_group.add_command(remove_faults)
