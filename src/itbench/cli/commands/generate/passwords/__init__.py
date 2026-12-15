"""Passwords command group — generate the passwords that are shared by all runs."""

import click

from itbench.cli.commands.generate.passwords.ansible_vault import passwords_ansible_vault_command


@click.group(name="passwords", help="Generate the passwords that are shared by all runs.")
def passwords_group() -> None: ...


passwords_group.add_command(passwords_ansible_vault_command)
