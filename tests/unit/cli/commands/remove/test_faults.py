"""Tests for the remove faults CLI command."""

import uuid

from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from itbench.cli.commands.remove.faults import remove_faults
from itbench.paths import workspace
from itbench.utils.runner import PlaybookError


def test_remove_faults_success() -> None:
    with patch("itbench.cli.playbook.run_playbook") as mock_run:
        mock_run.return_value = MagicMock()
        result = CliRunner().invoke(remove_faults, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Faults removed successfully" in result.output
    mock_run.assert_called_once()
    kwargs = mock_run.call_args.kwargs
    assert kwargs["playbook"] == "manage_faults.yaml"
    assert kwargs["tags"] == ["remove_faults"]
    assert kwargs["kubeconfig"] == "/kube.conf"
    assert kwargs["verbose"] is False
    assert kwargs["trial"] == workspace.run().trial()


def test_remove_faults_works_on_the_given_trial() -> None:
    run_id = uuid.uuid4()
    trial = workspace.run(run_id, 5).trial(2)

    with patch("itbench.cli.playbook.run_playbook") as mock_run:
        mock_run.return_value = MagicMock()
        result = CliRunner().invoke(
            remove_faults,
            ["--run", str(run_id), "--scenario", "5", "--trial", "2", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    kwargs = mock_run.call_args.kwargs
    assert kwargs["trial"] == trial
    assert (trial.invocations_directory / kwargs["invocation_id"] / "extra_vars.json").is_file()


def test_remove_faults_playbook_failure(tmp_path: Path) -> None:
    error = PlaybookError("manage_faults.yaml", 2, tmp_path)

    with patch("itbench.cli.playbook.run_playbook", side_effect=error):
        result = CliRunner().invoke(remove_faults, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Fault removal failed" in result.output
