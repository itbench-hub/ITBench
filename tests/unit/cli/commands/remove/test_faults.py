"""Tests for the remove faults CLI command."""

import uuid

from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.commands.remove.faults import remove_faults
from itbench.run import ITBenchRun
from itbench.workspace import workspace


def test_remove_faults_success() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(remove_faults, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Faults removed successfully" in result.output
    mock_run.assert_called_once()
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_faults.yaml"
    assert invocation.tags == ("remove_faults",)
    assert invocation.kubeconfig == "/kube.conf"
    assert invocation.trial == ITBenchRun().trial()
    assert mock_run.call_args.kwargs["verbose"] is False


def test_remove_faults_works_on_the_given_trial() -> None:
    run_id = uuid.uuid4()
    trial = ITBenchRun(run_id, 63).trial(2)

    with patch("ansible_runner.run", return_value=MagicMock(rc=0)) as mock_run:
        result = CliRunner().invoke(
            remove_faults,
            ["--run", str(run_id), "--scenario", "63", "--trial", "2", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    kwargs = mock_run.call_args.kwargs
    trial_directory = kwargs["extravars"]["itbench_trial_workspace_directory"]["records"]
    assert trial_directory == str(workspace.runs.trial(trial).directory)
    assert (Path(kwargs["artifact_dir"]) / "extra_vars.json").is_file()


def test_remove_faults_playbook_failure(tmp_path: Path) -> None:
    error = AnsibleRunnerInvocationError("manage_faults.yaml", 2, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        result = CliRunner().invoke(remove_faults, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Fault removal failed" in result.output
