"""Tests for the generate kubeconfig CLI command."""

import stat

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from click.testing import CliRunner
from kubernetes.client.exceptions import ApiException

from itbench.cli.commands.generate.kubeconfig import generate_kubeconfig_command
from itbench.utils.cluster import ClusterAccessBundle

KUBECONFIG = {"apiVersion": "v1", "kind": "Config", "users": [{"name": "u", "user": {"token": "secret-token"}}]}
EXPIRES = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def mock_access():
    bundle = ClusterAccessBundle(kubeconfig=KUBECONFIG, expires=EXPIRES, namespaces=["otel-demo"])
    with patch(
        "itbench.cli.commands.generate.kubeconfig.ITBenchEnvironmentCluster.create_agent_access", return_value=bundle
    ) as mock:
        yield mock


def test_prints_kubeconfig_on_stdout_by_default(mock_access) -> None:
    result = CliRunner().invoke(generate_kubeconfig_command, ["--mission", "diagnosis", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert yaml.safe_load(result.stdout) == KUBECONFIG
    assert "otel-demo" in result.stderr
    mock_access.assert_called_once_with(mission="diagnosis", minutes=15)


def test_writes_private_file_into_the_output_directory(mock_access, tmp_path: Path) -> None:
    output = tmp_path / "out" / "agent"

    result = CliRunner().invoke(
        generate_kubeconfig_command,
        ["--mission", "remediation", "--output", str(output), "--kubeconfig", "/kube.conf"],
    )

    written = output / "kubeconfig-remediation"
    assert result.exit_code == 0
    assert "secret-token" not in result.output
    assert yaml.safe_load(written.read_text(encoding="utf-8")) == KUBECONFIG
    assert stat.S_IMODE(written.stat().st_mode) == 0o600


def test_tightens_permissions_of_an_existing_file(mock_access, tmp_path: Path) -> None:
    existing = tmp_path / "kubeconfig-diagnosis"
    existing.write_text("old", encoding="utf-8")
    existing.chmod(0o644)

    result = CliRunner().invoke(
        generate_kubeconfig_command,
        ["--mission", "diagnosis", "--output", str(tmp_path), "--kubeconfig", "/kube.conf"],
    )

    assert result.exit_code == 0
    assert stat.S_IMODE(existing.stat().st_mode) == 0o600


def test_duration_option_sets_the_token_lifetime(mock_access) -> None:
    CliRunner().invoke(
        generate_kubeconfig_command,
        ["--mission", "diagnosis", "--duration", "45", "--kubeconfig", "/kube.conf"],
    )

    assert mock_access.call_args.kwargs["minutes"] == 45


@pytest.mark.parametrize("duration", ["0", "10", "14", "61"])
def test_rejects_durations_outside_the_supported_range(mock_access, duration: str) -> None:
    result = CliRunner().invoke(
        generate_kubeconfig_command,
        ["--mission", "diagnosis", "--duration", duration, "--kubeconfig", "/kube.conf"],
    )

    assert result.exit_code == 2
    mock_access.assert_not_called()


def test_requires_a_valid_mission(mock_access) -> None:
    result = CliRunner().invoke(generate_kubeconfig_command, ["--mission", "admin", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 2
    mock_access.assert_not_called()


def test_reports_missing_service_account() -> None:
    with patch(
        "itbench.cli.commands.generate.kubeconfig.ITBenchEnvironmentCluster.create_agent_access",
        side_effect=RuntimeError("Expected exactly one ServiceAccount, found 0."),
    ):
        result = CliRunner().invoke(
            generate_kubeconfig_command, ["--mission", "diagnosis", "--kubeconfig", "/kube.conf"]
        )

    assert result.exit_code == 1
    assert "found 0" in result.output


def test_reports_api_errors() -> None:
    with patch(
        "itbench.cli.commands.generate.kubeconfig.ITBenchEnvironmentCluster.create_agent_access",
        side_effect=ApiException(status=403, reason="Forbidden"),
    ):
        result = CliRunner().invoke(
            generate_kubeconfig_command, ["--mission", "diagnosis", "--kubeconfig", "/kube.conf"]
        )

    assert result.exit_code == 1
    assert "Forbidden" in result.output
