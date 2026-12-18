"""Tests for itbench generate passwords ansible-vault."""

import stat

from pathlib import Path

from click.testing import CliRunner

from itbench.cli.commands.generate.passwords import passwords_group
from itbench.cli.commands.generate.passwords.ansible_vault import passwords_ansible_vault_command
from itbench.workspace import workspace


def _password_file(tmp_path: Path) -> Path:
    return tmp_path / ".itbench" / "passwords" / "ansible-vault"


def test_creates_a_private_password_file(tmp_path: Path) -> None:
    result = CliRunner().invoke(passwords_ansible_vault_command, [])

    assert result.exit_code == 0
    assert workspace.passwords.ansible_vault == _password_file(tmp_path)
    assert stat.S_IMODE(_password_file(tmp_path).stat().st_mode) == 0o600
    assert workspace.passwords.read_ansible_vault()


def test_keeps_an_existing_password_without_force(tmp_path: Path) -> None:
    workspace.passwords.create_ansible_vault()
    existing = workspace.passwords.read_ansible_vault()

    result = CliRunner().invoke(passwords_ansible_vault_command, [])

    assert result.exit_code == 0
    assert "--force" in result.output
    assert workspace.passwords.read_ansible_vault() == existing


def test_force_replaces_the_password(tmp_path: Path) -> None:
    workspace.passwords.create_ansible_vault()
    existing = workspace.passwords.read_ansible_vault()

    result = CliRunner().invoke(passwords_ansible_vault_command, ["--force"])

    assert result.exit_code == 0
    assert workspace.passwords.read_ansible_vault() != existing


def test_is_registered_in_the_passwords_group() -> None:
    assert passwords_group.commands["ansible-vault"] is passwords_ansible_vault_command
