"""CLI command: itbench generate variables salt"""

import secrets

from pathlib import Path

import click

from itbench.cli.render import confirm_or_cancel, console
from itbench.paths import repository
from itbench.utils.ansible_vault import dump_vault_yaml, resolve_vault_password, vault_encrypt


def _output_path() -> Path:
    """Location of the salt group_vars file in the repository."""
    return repository.group_vars / "all" / "salt.yaml"


def _build_doc() -> dict[str, str]:
    """Build the salt group_vars dict, vault-encrypting a new random salt.

    The salt is hexadecimal, so it is alphanumeric and safe in the collector's replacement pattern.
    """
    vault_password = resolve_vault_password()
    return {
        "salt_itbench_kubernetes_topology_manager": vault_encrypt(secrets.token_hex(16), vault_password),
    }


@click.command(name="salt", help="Generate a vault-encrypted salt for hashing Secret values into the SRE group_vars.")
@click.option("-y", "--yes", is_flag=True, default=False, help="Overwrite an existing file without asking.")
def variables_salt_command(yes: bool) -> None:
    """Create a random salt, vault-encrypt it, and write the SRE ``group_vars/all/salt.yaml``.

    `itbench configure orchestrator` stores it in the Secret `itbench-salts`, which the benchmark workflow passes to
    every step as `ITBENCH_KUBERNETES_TOPOLOGY_MANAGER_SALT`.
    """
    output = _output_path()
    if output.exists() and not confirm_or_cancel(
        f"{output} already exists. Overwrite it?", yes, cancelled="Existing file kept."
    ):
        return

    doc = _build_doc()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        dump_vault_yaml(doc),
        encoding="utf-8",
    )
    console.print(f"\n[green]Salt written → {output}[/green]", soft_wrap=True)
