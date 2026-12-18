"""Tests for the configure orchestrator CLI command."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError, AnsibleRunnerOrchestratorInvocation
from itbench.cli.commands.configure.orchestrator import configure_orchestrator_command
from itbench.workspace import workspace


def test_configure_orchestrator_success() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(configure_orchestrator_command, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Orchestrator configured successfully" in result.output
    mock_run.assert_called_once()
    invocation = mock_run.call_args.args[0]
    assert isinstance(invocation, AnsibleRunnerOrchestratorInvocation)
    assert invocation.playbook == "manage_orchestrator.yaml"
    assert invocation.tags == ("configure",)
    assert invocation.extra_vars == {}
    assert invocation.kubeconfig == "/kube.conf"
    assert mock_run.call_args.kwargs["verbose"] is False


def test_configure_orchestrator_writes_extra_vars_into_the_orchestrator_workspace() -> None:
    with patch("ansible_runner.run", return_value=MagicMock(rc=0)) as mock_run:
        CliRunner().invoke(configure_orchestrator_command, ["--kubeconfig", "/kube.conf"])

    invocations = workspace.orchestrator.invocations_directory
    artifact_dir = Path(mock_run.call_args.kwargs["artifact_dir"])
    assert artifact_dir.parent == invocations
    assert (artifact_dir / "extra_vars.json").is_file()


def test_configure_orchestrator_uses_kubeconfig_environment_variable() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(configure_orchestrator_command, [], env={"KUBECONFIG": "/env.conf"})

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].kubeconfig == "/env.conf"


def test_configure_orchestrator_requires_a_kubeconfig() -> None:
    result = CliRunner().invoke(configure_orchestrator_command, [], env={"KUBECONFIG": None})

    assert result.exit_code != 0


def test_configure_orchestrator_verbose_streams_ansible_output() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(configure_orchestrator_command, ["-v", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.kwargs["verbose"] is True


def test_configure_orchestrator_playbook_failure_shows_ansible_output(tmp_path: Path) -> None:
    runner = CliRunner()
    error = AnsibleRunnerInvocationError("manage_orchestrator.yaml", 2, tmp_path, output="TASK [boom] fatal")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        result = runner.invoke(configure_orchestrator_command, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Orchestrator configuration failed" in result.output
    assert "TASK [boom] fatal" in result.output
