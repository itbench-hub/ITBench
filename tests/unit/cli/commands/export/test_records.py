"""Tests for the export records CLI command."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.commands.export.records import export_records
from itbench.run import ITBenchRun


def test_export_records_success() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(export_records, ["--kubeconfig", "/kube.conf", "-v"])

    assert result.exit_code == 0
    assert "Records exported successfully" in result.output
    mock_run.assert_called_once()
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_environment.yaml"
    assert invocation.tags == ("export",)
    assert invocation.extra_vars == {
        "environment_tool_management_enabled": False,
        "environment_application_management_enabled": False,
        "environment_recorder_management_enabled": True,
    }
    assert invocation.kubeconfig == "/kube.conf"
    assert invocation.trial == ITBenchRun().trial()
    assert mock_run.call_args.kwargs["verbose"] is True


def test_export_records_exports_the_given_trial() -> None:
    trial = ITBenchRun(scenario=63).trial(2)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(export_records, ["--scenario", "63", "--trial", "2", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].trial == trial


def test_export_records_does_not_record_credentials(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ITBENCH_S3_PASSWORD", "super-secret")  # pragma: allowlist secret

    with patch("ansible_runner.run", return_value=MagicMock(rc=0)):
        result = CliRunner().invoke(export_records, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    recorded = list(tmp_path.rglob("extra_vars.json"))
    assert recorded
    written = "".join(path.read_text(encoding="utf-8") for path in recorded)
    assert "super-secret" not in written
    assert "super-secret" not in result.output


def test_export_records_playbook_failure(tmp_path: Path) -> None:
    error = AnsibleRunnerInvocationError("manage_environment.yaml", 2, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        result = CliRunner().invoke(export_records, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Record export failed" in result.output
