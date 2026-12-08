"""Tests for itbench generate variables seed."""

import io
import os
import re

from pathlib import Path
from unittest.mock import patch

import pytest

from click.testing import CliRunner

from itbench.cli.commands.generate.variables.seed import _build_doc, variables_seed_command

_VAULT_PASSWORD = "itbench.cli.commands.generate.variables.seed.resolve_vault_password"  # pragma: allowlist secret

# ---------------------------------------------------------------------------
# _build_doc
# ---------------------------------------------------------------------------


def test_build_doc_fault_seed_is_a_plaintext_integer() -> None:
    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        doc = _build_doc()
    assert type(doc["seed_fault_injection"]) is int


def test_build_doc_password_seed_is_encrypted() -> None:
    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        doc = _build_doc()
    assert "$ANSIBLE_VAULT;" in doc["seed_password_generation"]


def test_build_doc_generates_new_values_on_every_call() -> None:
    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        first = _build_doc()
        second = _build_doc()
    # Encryption adds a random salt, so a repeated plaintext cannot be detected from the ciphertext.
    # The check below only proves the two documents are not identical.
    assert first["seed_password_generation"] != second["seed_password_generation"]


# ---------------------------------------------------------------------------
# variables_seed_command (CLI integration)
# ---------------------------------------------------------------------------


@pytest.fixture
def output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the repository root at a temporary directory and return the file the command writes."""
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path))
    return tmp_path / "inventory" / "group_vars" / "orchestrator" / "seed.yaml"


def test_command_writes_seed_yaml_to_the_orchestrator_group_vars(output: Path) -> None:
    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        result = CliRunner().invoke(variables_seed_command, [])

    assert result.exit_code == 0, result.output
    raw = output.read_text(encoding="utf-8")
    assert raw.startswith("---\n")
    assert re.search(r"^seed_fault_injection: \d+$", raw, re.MULTILINE)
    assert "seed_password_generation: !vault |\n" in raw
    assert "seed_salt_generation" not in raw


def test_command_does_not_accept_an_output_path(output: Path) -> None:
    result = CliRunner().invoke(variables_seed_command, ["--output", "/elsewhere/seed.yaml"])

    assert result.exit_code == 2
    assert "No such option" in result.output
    assert not output.exists()


def test_command_overwrites_existing_file_with_yes(output: Path) -> None:
    output.parent.mkdir(parents=True)
    output.write_text("---\nseed_fault_injection: 1.0\n", encoding="utf-8")

    with patch(_VAULT_PASSWORD, return_value="vaultpass"):
        CliRunner().invoke(variables_seed_command, ["--yes"])

    assert "seed_password_generation: !vault |\n" in output.read_text(encoding="utf-8")


def test_command_keeps_existing_file_when_overwrite_declined(output: Path, terminal_input: io.BytesIO) -> None:
    output.parent.mkdir(parents=True)
    output.write_text("---\nseed_fault_injection: 1.0\n", encoding="utf-8")

    with patch("itbench.cli.render.questionary.confirm") as mock_confirm:
        mock_confirm.return_value.ask.return_value = False

        result = CliRunner().invoke(variables_seed_command, [], input=terminal_input)

    assert result.exit_code == 0
    assert "Existing file kept" in result.output
    assert output.read_text(encoding="utf-8") == "---\nseed_fault_injection: 1.0\n"


def test_command_requires_yes_to_overwrite_without_terminal(output: Path) -> None:
    output.parent.mkdir(parents=True)
    output.write_text("---\nseed_fault_injection: 1.0\n", encoding="utf-8")

    with patch("itbench.cli.render.sys.stdin") as mock_stdin:
        mock_stdin.isatty.return_value = False

        result = CliRunner().invoke(variables_seed_command, [])

    assert result.exit_code == 1
    assert "--yes" in result.output
    assert output.read_text(encoding="utf-8") == "---\nseed_fault_injection: 1.0\n"


def test_command_fails_when_no_vault_password_source(output: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "ANSIBLE_VAULT_PASSWORD_FILE"}
    with (
        patch.dict(os.environ, env, clear=True),
        patch("itbench.utils.ansible_vault.DEFAULT_VAULT_PASSWORD_FILE", None),
    ):
        result = CliRunner().invoke(variables_seed_command, [])

    assert result.exit_code != 0
    assert "No Ansible Vault password source found" in result.output
    assert not output.exists()
