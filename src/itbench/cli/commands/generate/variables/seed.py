"""CLI command: itbench generate variables seed"""

import secrets

from datetime import UTC, datetime
from pathlib import Path

import click

from itbench.cli.render import confirm_or_cancel, console
from itbench.paths import repository
from itbench.utils.ansible_vault import dump_vault_yaml, resolve_vault_password, vault_encrypt


def _output_path() -> Path:
    """Location of the seed group_vars file in the repository."""
    return repository.group_vars / "orchestrator" / "seed.yaml"


def _build_doc() -> dict[str, object]:
    """Build the seed group_vars dict.

    The fault seed is the current epoch second, as an integer. The password seed is random and vault-encrypted.
    """
    vault_password = resolve_vault_password()
    return {
        "seed_fault_injection": int(datetime.now(UTC).timestamp()),
        "seed_password_generation": vault_encrypt(secrets.token_hex(32), vault_password),
    }


@click.command(name="seed", help="Generate fault and password seeds into the SRE group_vars.")
@click.option("-y", "--yes", is_flag=True, default=False, help="Overwrite an existing file without asking.")
def variables_seed_command(yes: bool) -> None:
    """Create the seeds and write the SRE ``group_vars/orchestrator/seed.yaml``.

    The benchmark workflow passes them to every step as `ITBENCH_FAULT_SEED` and `ITBENCH_PASSWORD_SEED`.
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
    console.print(f"\n[green]Seeds written → {output}[/green]", soft_wrap=True)
