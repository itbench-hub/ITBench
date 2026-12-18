"""CLI command: itbench generate passwords ansible-vault"""

import click

from rich.markup import escape

from itbench.cli.render import console, report_written
from itbench.workspace import workspace


@click.command(name="ansible-vault", help="Generate the Ansible Vault password file in the ITBench workspace.")
@click.option("--force", is_flag=True, default=False, help="Replace an existing password file.")
def passwords_ansible_vault_command(force: bool) -> None:
    """Write a random Ansible Vault password to ``passwords/ansible-vault`` in the workspace.

    Without --force an existing password file is kept and the command succeeds, so it can run on every install.
    Replacing the password makes every file that was encrypted with it unreadable.
    """
    passwords = workspace.passwords
    path = passwords.ansible_vault
    if passwords.create_ansible_vault(force=force):
        report_written("Ansible Vault password written", path)
    else:
        message = f"{escape(str(path))} already exists. Pass --force to override old password with a new one."
        console.print(f"[dim]{message}[/dim]", soft_wrap=True)
