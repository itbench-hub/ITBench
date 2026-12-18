"""Tests for the undeploy environment CLI command."""

import io

from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.commands.undeploy.environment import undeploy_environment
from itbench.run import ITBenchRun

_VARIABLES = [
    "environment_application_management_enabled",
    "environment_agent_management_enabled",
    "environment_recorder_management_enabled",
    "environment_tool_management_enabled",
]


def _steps(mock_run: MagicMock) -> list[AnsibleRunnerInvocation]:
    return [call.args[0] for call in mock_run.call_args_list]


def _assert_steps(mock_run: MagicMock, variables: list[str], trial_number: int = 1) -> None:
    """Assert that the uninstall steps enabled by *variables* ran in order, on the default run."""
    steps = _steps(mock_run)
    assert [step.extra_vars for step in steps] == [{variable: True} for variable in variables]
    for step in steps:
        assert step.playbook == "manage_environment.yaml"
        assert step.tags == ("uninstall",)
        assert step.kubeconfig == "/kube.conf"
        assert step.trial == ITBenchRun().trial(trial_number)


def test_undeploy_environment_with_yes_flag_success() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(undeploy_environment, ["-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Environment undeployed successfully" in result.output
    _assert_steps(mock_run, _VARIABLES)


def test_undeploy_environment_works_on_the_given_trial() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(undeploy_environment, ["-y", "--trial", "3", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    _assert_steps(mock_run, _VARIABLES, trial_number=3)


def test_undeploy_environment_gives_every_step_its_own_invocation() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        CliRunner().invoke(undeploy_environment, ["-y", "--kubeconfig", "/kube.conf"])

    assert len({step.id for step in _steps(mock_run)}) == 4


def test_undeploy_environment_prompt_confirmed(terminal_input: io.BytesIO) -> None:
    runner = CliRunner()

    with (
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_confirm.return_value.ask.return_value = True

        result = runner.invoke(undeploy_environment, ["--kubeconfig", "/kube.conf"], input=terminal_input)

    assert result.exit_code == 0
    assert "Environment undeployed successfully" in result.output
    assert mock_run.call_count == 4
    assert mock_confirm.call_args.args[0] == "Are you sure you want to undeploy the environment?"


def test_undeploy_environment_prompt_cancelled(terminal_input: io.BytesIO) -> None:
    runner = CliRunner()

    with (
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_confirm.return_value.ask.return_value = False

        result = runner.invoke(undeploy_environment, ["--kubeconfig", "/kube.conf"], input=terminal_input)

    assert result.exit_code == 0
    assert "Undeployment cancelled" in result.output
    mock_run.assert_not_called()


def test_undeploy_environment_without_terminal_requires_yes() -> None:
    runner = CliRunner()

    with (
        patch("itbench.cli.render.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(undeploy_environment, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "--yes" in result.output
    mock_run.assert_not_called()


def test_undeploy_environment_only_applications_leaves_agents_and_tools(terminal_input: io.BytesIO) -> None:
    runner = CliRunner()

    with (
        patch("itbench.cli.render.questionary.confirm") as mock_confirm,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_confirm.return_value.ask.return_value = True

        result = runner.invoke(
            undeploy_environment,
            ["--only", "applications", "--kubeconfig", "/kube.conf"],
            input=terminal_input,
        )

    assert result.exit_code == 0
    _assert_steps(mock_run, _VARIABLES[:1])
    assert mock_confirm.call_args.args[0] == "Are you sure you want to undeploy the environment applications?"


def test_undeploy_environment_does_not_offer_only_tools() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(undeploy_environment, ["--only", "tools", "-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 2
    mock_run.assert_not_called()


def test_undeploy_environment_verbose_streams_ansible_output() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(undeploy_environment, ["-y", "-v", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert [c.kwargs["verbose"] for c in mock_run.call_args_list] == [True, True, True, True]


def test_undeploy_environment_applications_failure_aborts_agents_recorders_and_tools(tmp_path: Path) -> None:
    runner = CliRunner()
    error = AnsibleRunnerInvocationError("manage_environment.yaml", 2, tmp_path, output="TASK [boom] fatal")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run:
        result = runner.invoke(undeploy_environment, ["-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Environment undeploy failed" in result.output
    assert "TASK [boom] fatal" in result.output
    assert mock_run.call_count == 1


def test_undeploy_environment_agents_failure_aborts_recorders_and_tools(tmp_path: Path) -> None:
    runner = CliRunner()
    error = AnsibleRunnerInvocationError("manage_environment.yaml", 2, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=[MagicMock(), error]) as mock_run:
        result = runner.invoke(undeploy_environment, ["-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Environment undeploy failed" in result.output
    assert mock_run.call_count == 2


def test_undeploy_environment_recorders_failure_aborts_tools(tmp_path: Path) -> None:
    runner = CliRunner()
    error = AnsibleRunnerInvocationError("manage_environment.yaml", 2, tmp_path)

    with patch.object(
        AnsibleRunnerInvocation, "run", autospec=True, side_effect=[MagicMock(), MagicMock(), error]
    ) as mock_run:
        result = runner.invoke(undeploy_environment, ["-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Environment undeploy failed" in result.output
    assert mock_run.call_count == 3


def test_undeploy_environment_tools_failure(tmp_path: Path) -> None:
    runner = CliRunner()
    error = AnsibleRunnerInvocationError("manage_environment.yaml", 2, tmp_path)

    with patch.object(
        AnsibleRunnerInvocation, "run", autospec=True, side_effect=[MagicMock(), MagicMock(), MagicMock(), error]
    ) as mock_run:
        result = runner.invoke(undeploy_environment, ["-y", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Environment undeploy failed" in result.output
    assert mock_run.call_count == 4
