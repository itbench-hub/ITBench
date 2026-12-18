"""Tests for the shared playbook step runner."""

from pathlib import Path
from unittest.mock import patch

import pytest

from itbench.ansible import AnsibleRunner, AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.playbook import run_step
from itbench.repository import ITBenchRepository
from itbench.workspace import ITBenchWorkspace


@pytest.fixture
def invocation(tmp_path: Path) -> AnsibleRunnerInvocation:
    runner = AnsibleRunner(ITBenchRepository(tmp_path / "repository"), ITBenchWorkspace(tmp_path / "workspace"))
    return runner.orchestrator_invocation("my.yaml", extra_vars={"k": "v"}, tags=["install"])


def _run(invocation: AnsibleRunnerInvocation, verbose: bool = False) -> None:
    run_step(invocation, status="Working…", failure="My step", verbose=verbose)


def test_run_step_runs_the_invocation(invocation: AnsibleRunnerInvocation) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        _run(invocation, verbose=True)

    mock_run.assert_called_once_with(invocation, verbose=True)


def test_run_step_shows_spinner_unless_verbose(invocation: AnsibleRunnerInvocation) -> None:
    with (
        patch.object(AnsibleRunnerInvocation, "run", autospec=True),
        patch("itbench.cli.playbook.console") as mock_console,
    ):
        _run(invocation, verbose=False)

    mock_console.status.assert_called_once_with("Working…")
    mock_console.print.assert_called_once()
    assert str(invocation.extra_vars_file) in mock_console.print.call_args.args[0]


def test_run_step_replaces_spinner_with_a_plain_line_when_verbose(invocation: AnsibleRunnerInvocation) -> None:
    with (
        patch.object(AnsibleRunnerInvocation, "run", autospec=True),
        patch("itbench.cli.playbook.console") as mock_console,
    ):
        _run(invocation, verbose=True)

    mock_console.status.assert_not_called()
    assert mock_console.print.call_count == 2
    assert str(invocation.extra_vars_file) in mock_console.print.call_args_list[0].args[0]


def test_run_step_prints_captured_output_and_exits_on_failure(
    invocation: AnsibleRunnerInvocation, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    error = AnsibleRunnerInvocationError("my.yaml", 2, tmp_path, output="TASK [boom] [not markup]")

    with (
        patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error),
        pytest.raises(SystemExit) as excinfo,
    ):
        _run(invocation)

    assert excinfo.value.code == 1
    stderr = capsys.readouterr().err
    assert "TASK [boom] [not markup]" in stderr
    assert "My step failed" in stderr


def test_run_step_does_not_repeat_streamed_output_on_failure(
    invocation: AnsibleRunnerInvocation, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    error = AnsibleRunnerInvocationError("my.yaml", 2, tmp_path, output="")

    with (
        patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error),
        pytest.raises(SystemExit),
    ):
        _run(invocation, verbose=True)

    assert "My step failed" in capsys.readouterr().err
