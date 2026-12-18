"""Tests for the deploy orchestrator CLI command."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError, AnsibleRunnerOrchestratorInvocation
from itbench.cli.commands.deploy.orchestrator import deploy_orchestrator
from itbench.workspace import workspace


def test_deploy_orchestrator_success() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(deploy_orchestrator, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Orchestrator deployed successfully" in result.output
    mock_run.assert_called_once()
    invocation = mock_run.call_args.args[0]
    assert isinstance(invocation, AnsibleRunnerOrchestratorInvocation)
    assert invocation.playbook == "manage_orchestrator.yaml"
    assert invocation.tags == ("install",)
    assert invocation.extra_vars == {}
    assert invocation.kubeconfig == "/kube.conf"
    assert mock_run.call_args.kwargs["verbose"] is False


def test_deploy_orchestrator_writes_extra_vars_into_the_orchestrator_workspace() -> None:
    runner = CliRunner()

    with patch("ansible_runner.run", return_value=MagicMock(rc=0)) as mock_run:
        runner.invoke(deploy_orchestrator, ["--kubeconfig", "/kube.conf"])

    invocations = workspace.orchestrator.invocations_directory
    artifact_dir = Path(mock_run.call_args.kwargs["artifact_dir"])
    assert artifact_dir.parent == invocations
    assert (artifact_dir / "extra_vars.json").is_file()


def test_deploy_orchestrator_verbose_streams_ansible_output() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(deploy_orchestrator, ["-v", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.kwargs["verbose"] is True


def test_deploy_orchestrator_playbook_failure_shows_ansible_output(tmp_path: Path) -> None:
    runner = CliRunner()
    error = AnsibleRunnerInvocationError("manage_orchestrator.yaml", 2, tmp_path, output="TASK [boom] fatal")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        result = runner.invoke(deploy_orchestrator, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Orchestrator deploy failed" in result.output
    assert "TASK [boom] fatal" in result.output
