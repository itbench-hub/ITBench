"""Tests for the undeploy orchestrator CLI command."""

import io

from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError, AnsibleRunnerOrchestratorInvocation
from itbench.cli.commands.undeploy.orchestrator import undeploy_orchestrator


def test_undeploy_orchestrator_with_yes_flag_success() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(undeploy_orchestrator, ["-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Orchestrator undeployed successfully" in result.output
    mock_run.assert_called_once()
    invocation = mock_run.call_args.args[0]
    assert isinstance(invocation, AnsibleRunnerOrchestratorInvocation)
    assert invocation.playbook == "manage_orchestrator.yaml"
    assert invocation.extra_vars == {}
    assert invocation.tags == ("uninstall",)
    assert invocation.kubeconfig == "/kube.conf"
    assert mock_run.call_args.kwargs["verbose"] is False


def test_undeploy_orchestrator_prompt_confirmed(terminal_input: io.BytesIO) -> None:
    runner = CliRunner()

    with (
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_confirm.return_value.ask.return_value = True

        result = runner.invoke(undeploy_orchestrator, ["--kubeconfig", "/kube.conf"], input=terminal_input)

    assert result.exit_code == 0
    assert "Orchestrator undeployed successfully" in result.output
    mock_run.assert_called_once()


def test_undeploy_orchestrator_prompt_cancelled(terminal_input: io.BytesIO) -> None:
    runner = CliRunner()

    with (
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_confirm.return_value.ask.return_value = False

        result = runner.invoke(undeploy_orchestrator, ["--kubeconfig", "/kube.conf"], input=terminal_input)

    assert result.exit_code == 0
    assert "Undeployment cancelled" in result.output
    mock_run.assert_not_called()


def test_undeploy_orchestrator_without_terminal_requires_yes() -> None:
    runner = CliRunner()

    with (
        patch("itbench.cli.render.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(undeploy_orchestrator, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "--yes" in result.output
    mock_run.assert_not_called()


def test_undeploy_orchestrator_verbose_streams_ansible_output() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(undeploy_orchestrator, ["-y", "-v", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.kwargs["verbose"] is True


def test_undeploy_orchestrator_playbook_failure_shows_ansible_output(tmp_path: Path) -> None:
    runner = CliRunner()
    error = AnsibleRunnerInvocationError("manage_orchestrator.yaml", 2, tmp_path, output="TASK [boom] fatal")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        result = runner.invoke(undeploy_orchestrator, ["-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Orchestrator undeploy failed" in result.output
    assert "TASK [boom] fatal" in result.output
