"""CLI command: itbench generate variables aws"""

from pathlib import Path

import click
import questionary

from itbench.ansible import AnsibleVaultError, vault
from itbench.cli.render import confirm_or_cancel, console
from itbench.repository import repository


def _output_path() -> Path:
    """Location of the AWS group_vars file in the repository."""
    return repository.group_vars_file("all", "aws")


def _prompt() -> dict[str, str]:
    """Interactively collect AWS credentials."""
    console.print("[bold]Configure AWS credentials[/bold]\n")

    region = questionary.text("AWS region:", default="us-east-1").ask()
    if region is None:
        raise click.Abort()

    access_key_id = questionary.text("Access key ID:").ask()
    if access_key_id is None:
        raise click.Abort()

    secret_access_key = questionary.password("Secret access key:").ask()
    if secret_access_key is None:
        raise click.Abort()

    return {
        "aws_region": region,
        "aws_access_key_id": access_key_id,
        "aws_secret_access_key": secret_access_key,
    }


def _build_doc(creds: dict[str, str]) -> dict[str, str]:
    """Build the AWS group_vars dict, vault-encrypting the sensitive values."""
    return {
        "aws_region": creds["aws_region"],
        "aws_access_key_id": vault.encrypt(creds["aws_access_key_id"]),
        "aws_secret_access_key": vault.encrypt(creds["aws_secret_access_key"]),
    }


@click.command(name="aws", help="Generate vault-encrypted AWS credentials into the SRE group_vars.")
@click.option("-y", "--yes", is_flag=True, default=False, help="Overwrite an existing file without asking.")
def variables_aws_command(yes: bool) -> None:
    """Prompt for AWS credentials, vault-encrypt them, and write the SRE ``group_vars/all/aws.yaml``."""
    output = _output_path()
    if output.exists() and not confirm_or_cancel(
        f"{output} already exists. Overwrite it?", yes, cancelled="Existing file kept."
    ):
        return

    creds = _prompt()
    try:
        doc = _build_doc(creds)
    except AnsibleVaultError as exc:
        raise click.ClickException(str(exc)) from exc
    written = repository.write_group_vars("all", "aws", vault.dump(doc))
    console.print(f"\n[green]AWS credentials written → {written}[/green]", soft_wrap=True)
