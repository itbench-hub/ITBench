"""Tests for the generate bundle CLI command."""

import json

from pathlib import Path
from unittest.mock import patch

import yaml

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.commands.generate.bundle import generate_bundle_command
from itbench.run import ITBenchRun, ITBenchTrial
from itbench.workspace import workspace

SERVERS = ("jaeger", "opencost", "prometheus")
MCP = {
    "mcp": {
        "certificateAuthority": {"certificate": "-----BEGIN CERTIFICATE-----"},
        "servers": {name: {"enabled": False, "endpoint": f"https://10.0.0.1:8443/mcp/{name}"} for name in SERVERS},
    }
}


def _kubeconfig(tmp_path: Path) -> Path:
    path = tmp_path / "kubeconfig"
    path.write_text(
        yaml.safe_dump(
            {
                "current-context": "c",
                "clusters": [{"name": "k", "cluster": {"server": "https://127.0.0.1:6443"}}],
                "contexts": [{"name": "c", "context": {"cluster": "k", "user": "u"}}],
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_artifacts(trial: ITBenchTrial, token: str | None) -> Path:
    artifacts = workspace.runs.trial(trial).artifacts_directory
    artifacts.mkdir(parents=True, exist_ok=True)
    (artifacts / "mcp.json").write_text(json.dumps(MCP), encoding="utf-8")
    if token is not None:
        (artifacts / "agent-diagnosis-token").write_text(token, encoding="utf-8")
    return artifacts


def test_generate_bundle_runs_the_generate_tasks_and_writes_the_bundle(tmp_path: Path) -> None:
    trial = ITBenchRun().trial()
    artifacts = _write_artifacts(trial, "diagnosis-token")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(generate_bundle_command, ["--kubeconfig", str(_kubeconfig(tmp_path)), "-v"])

    assert result.exit_code == 0, result.output
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_environment.yaml"
    assert invocation.tags == ("generate",)
    assert invocation.extra_vars == {
        "environment_tool_management_enabled": False,
        "environment_application_management_enabled": False,
        "environment_agent_management_enabled": True,
        "environment_recorder_management_enabled": False,
    }
    assert invocation.trial == trial
    assert mock_run.call_args.kwargs["verbose"] is True
    document = json.loads((artifacts / "bundle.json").read_text(encoding="utf-8"))
    assert document["kubeconfigs"]["diagnosis"]["users"][0]["user"] == {"token": "diagnosis-token"}
    assert document["kubeconfigs"]["remediation"] is None
    assert "diagnosis-token" not in result.output
    assert "bundle.json" in result.output


def test_generate_bundle_uses_the_given_trial(tmp_path: Path) -> None:
    trial = ITBenchRun(scenario=63).trial(2)
    _write_artifacts(trial, None)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            generate_bundle_command,
            ["--scenario", "63", "--trial", "2", "--kubeconfig", str(_kubeconfig(tmp_path))],
        )

    assert result.exit_code == 0, result.output
    assert mock_run.call_args.args[0].trial == trial


def test_generate_bundle_reports_a_missing_deployment(tmp_path: Path) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True):
        result = CliRunner().invoke(generate_bundle_command, ["--kubeconfig", str(_kubeconfig(tmp_path))])

    assert result.exit_code == 1
    assert "deploy environment" in " ".join(result.output.split())


def test_generate_bundle_playbook_failure(tmp_path: Path) -> None:
    error = AnsibleRunnerInvocationError("manage_environment.yaml", 2, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        result = CliRunner().invoke(generate_bundle_command, ["--kubeconfig", str(_kubeconfig(tmp_path))])

    assert result.exit_code == 1
    assert "Bundle generation failed" in result.output
