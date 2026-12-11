"""Tests for itbench generate variables salt."""

import io
import os

from pathlib import Path
from unittest.mock import patch

import pytest

from click.testing import CliRunner

from itbench.cli.commands.generate.variables.salt import _build_doc, variables_salt_command

_VAULT_PASSWORD = "itbench.cli.commands.generate.variables.salt.resolve_vault_password"  # pragma: allowlist secret

# ---------------------------------------------------------------------------
# _build_doc
# ---------------------------------------------------------------------------


def test_build_doc_salt_is_encrypted() -> None:
    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        doc = _build_doc()
    assert "$ANSIBLE_VAULT;" in doc["salt_itbench_kubernetes_topology_manager"]


def test_build_doc_generates_new_values_on_every_call() -> None:
    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        first = _build_doc()
        second = _build_doc()
    # Encryption adds a random salt, so a repeated plaintext cannot be detected from the ciphertext.
    # The check below only proves the two documents are not identical.
    assert first["salt_itbench_kubernetes_topology_manager"] != second["salt_itbench_kubernetes_topology_manager"]


def test_build_doc_plaintext_is_32_alphanumeric_characters() -> None:
    plaintexts: list[str] = []

    def capture(plaintext: str, _vault_password: str) -> str:
        plaintexts.append(plaintext)
        return "$ANSIBLE_VAULT;"

    with (
        patch(_VAULT_PASSWORD, return_value="vaultpass"),
        patch("itbench.cli.commands.generate.variables.salt.vault_encrypt", side_effect=capture),
    ):
        _build_doc()

    assert len(plaintexts) == 1
    assert len(plaintexts[0]) == 32
    assert plaintexts[0].isalnum()


# ---------------------------------------------------------------------------
# variables_salt_command (CLI integration)
# ---------------------------------------------------------------------------


@pytest.fixture
def output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the repository root at a temporary directory and return the file the command writes."""
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path))
    return tmp_path / "inventory" / "group_vars" / "all" / "salt.yaml"


def test_command_writes_salt_yaml_to_the_all_group_vars(output: Path) -> None:
    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        result = CliRunner().invoke(variables_salt_command, [])

    assert result.exit_code == 0, result.output
    raw = output.read_text(encoding="utf-8")
    assert raw.startswith("---\n")
    assert "salt_itbench_kubernetes_topology_manager: !vault |\n" in raw


def test_command_does_not_accept_an_output_path(output: Path) -> None:
    result = CliRunner().invoke(variables_salt_command, ["--output", "/elsewhere/salt.yaml"])

    assert result.exit_code == 2
    assert "No such option" in result.output
    assert not output.exists()


def test_command_overwrites_existing_file_with_yes(output: Path) -> None:
    output.parent.mkdir(parents=True)
    output.write_text("---\nsalt_itbench_kubernetes_topology_manager: old\n", encoding="utf-8")

    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        CliRunner().invoke(variables_salt_command, ["--yes"])

    assert "salt_itbench_kubernetes_topology_manager: !vault |\n" in output.read_text(encoding="utf-8")


def test_command_keeps_existing_file_when_overwrite_declined(output: Path, terminal_input: io.BytesIO) -> None:
    output.parent.mkdir(parents=True)
    output.write_text("---\nsalt_itbench_kubernetes_topology_manager: old\n", encoding="utf-8")

    with patch("itbench.cli.render.questionary.confirm") as mock_confirm:
        mock_confirm.return_value.ask.return_value = False

        result = CliRunner().invoke(variables_salt_command, [], input=terminal_input)

    assert result.exit_code == 0
    assert "Existing file kept" in result.output
    assert output.read_text(encoding="utf-8") == "---\nsalt_itbench_kubernetes_topology_manager: old\n"


def test_command_requires_yes_to_overwrite_without_terminal(output: Path) -> None:
    output.parent.mkdir(parents=True)
    output.write_text("---\nsalt_itbench_kubernetes_topology_manager: old\n", encoding="utf-8")

    with patch("itbench.cli.render.sys.stdin") as mock_stdin:
        mock_stdin.isatty.return_value = False

        result = CliRunner().invoke(variables_salt_command, [])

    assert result.exit_code == 1
    assert "--yes" in result.output
    assert output.read_text(encoding="utf-8") == "---\nsalt_itbench_kubernetes_topology_manager: old\n"


def test_command_fails_when_no_vault_password_source(output: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "ANSIBLE_VAULT_PASSWORD_FILE"}
    with (
        patch.dict(os.environ, env, clear=True),
        patch("itbench.utils.ansible_vault.DEFAULT_VAULT_PASSWORD_FILE", None),
    ):
        result = CliRunner().invoke(variables_salt_command, [])

    assert result.exit_code != 0
    assert "No Ansible Vault password source found" in result.output
    assert not output.exists()
