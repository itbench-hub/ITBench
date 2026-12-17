"""Tests for the schedule benchmark CLI command."""

import uuid

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from click.testing import CliRunner

from itbench.ansible import AnsiblePlaybookError, AnsibleRunnerInvocation, AnsibleRunnerOrchestratorInvocation
from itbench.cli.commands.schedule.benchmark import schedule_benchmark
from itbench.repository import ITBenchRepository
from itbench.workspace import workspace

S3 = "---\nstorage_s3_bucket: bucket\nstorage_s3_endpoint: https://s3.example.com\nstorage_s3_directory: runs\n"


@pytest.fixture(autouse=True)
def _known_scenarios(tmp_path: Path):
    repo = ITBenchRepository(tmp_path)
    (repo.scenarios / "1").mkdir(parents=True)
    (repo.scenarios / "5").mkdir(parents=True)
    with (
        patch("itbench.cli.options.repository", repo),
        patch("itbench.cli.commands.schedule.benchmark.repository", repo),
    ):
        yield repo


def test_schedule_benchmark_success_with_defaults() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Scheduled 1 trial(s) of scenario 5" in result.output
    mock_run.assert_called_once()
    invocation = mock_run.call_args.args[0]
    assert isinstance(invocation, AnsibleRunnerOrchestratorInvocation)
    assert invocation.playbook == "manage_orchestrator.yaml"
    assert invocation.tags == ("schedule",)
    assert invocation.extra_vars == {
        "argo_run_id": invocation.extra_vars["argo_run_id"],
        "argo_benchmark_scenario": "5",
        "argo_benchmark_trials": 1,
        "argo_benchmark_variant": "full",
    }
    assert invocation.kubeconfig == "/kube.conf"
    assert mock_run.call_args.kwargs["verbose"] is False


def test_schedule_benchmark_creates_a_new_run_on_every_call() -> None:
    run_ids = []
    for _ in range(2):
        with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
            CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--kubeconfig", "/kube.conf"])
        run_ids.append(mock_run.call_args.args[0].extra_vars["argo_run_id"])

    assert run_ids[0] != run_ids[1]
    assert [str(uuid.UUID(run_id)) for run_id in run_ids] == run_ids


def test_schedule_benchmark_uses_the_given_run() -> None:
    run_id = uuid.uuid4()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            schedule_benchmark, ["--scenario", "5", "--run", str(run_id), "--kubeconfig", "/kube.conf"]
        )

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].extra_vars["argo_run_id"] == str(run_id)


def test_schedule_benchmark_rejects_a_run_that_is_not_a_uuid() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            schedule_benchmark, ["--scenario", "5", "--run", "../x", "--kubeconfig", "/kube.conf"]
        )

    assert result.exit_code == 2
    mock_run.assert_not_called()


def test_schedule_benchmark_passes_trials_and_variant() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            schedule_benchmark,
            ["--scenario", "1", "--trials", "3", "--variant", "setup", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    assert "Scheduled 3 trial(s) of scenario 1" in result.output
    extra_vars = mock_run.call_args.args[0].extra_vars
    assert extra_vars["argo_benchmark_trials"] == 3
    assert extra_vars["argo_benchmark_variant"] == "setup"


def test_schedule_benchmark_passes_seed_when_given() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            schedule_benchmark, ["--scenario", "5", "--seed", "1234", "--kubeconfig", "/kube.conf"]
        )

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].extra_vars["argo_benchmark_fault_injection_seed"] == 1234


def test_schedule_benchmark_warns_without_storage(_known_scenarios: ITBenchRepository) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "will not save any data" in " ".join(result.stderr.split())
    mock_run.assert_called_once()


@pytest.mark.parametrize(
    "content",
    ["---\nstorage_s3_bucket: bucket\n", "---\nstorage_s3_endpoint: https://s3.example.com\n", "---\n# commented\n"],
)
def test_schedule_benchmark_warns_when_the_bucket_or_the_endpoint_is_missing(
    _known_scenarios: ITBenchRepository, content: str
) -> None:
    _known_scenarios.write_group_vars("storage", "s3", content)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True):
        result = CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "will not save any data" in " ".join(result.stderr.split())


def test_schedule_benchmark_does_not_warn_with_storage(_known_scenarios: ITBenchRepository) -> None:
    _known_scenarios.write_group_vars("storage", "s3", S3)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True):
        result = CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "will not save any data" not in " ".join(result.stderr.split())


def test_schedule_benchmark_rejects_non_integer_seed() -> None:
    result = CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--seed", "abc", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 2


def test_schedule_benchmark_writes_extra_vars_into_the_orchestrator_workspace() -> None:
    with patch("ansible_runner.run", return_value=MagicMock(rc=0)) as mock_run:
        CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    invocations = workspace.orchestrator.invocations_directory
    artifact_dir = Path(mock_run.call_args.kwargs["artifact_dir"])
    assert artifact_dir.parent == invocations
    assert (artifact_dir / "extra_vars.json").is_file()


def test_schedule_benchmark_verbose_streams_ansible_output() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(schedule_benchmark, ["-v", "--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.kwargs["verbose"] is True


def test_schedule_benchmark_rejects_unknown_scenario() -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(schedule_benchmark, ["--scenario", "99", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "not found" in result.output
    mock_run.assert_not_called()


@pytest.mark.parametrize("trials", ["0", "-1"])
def test_schedule_benchmark_rejects_non_positive_trials(trials: str) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            schedule_benchmark, ["--scenario", "5", "--trials", trials, "--kubeconfig", "/kube.conf"]
        )

    assert result.exit_code != 0
    mock_run.assert_not_called()


def test_schedule_benchmark_rejects_unknown_variant() -> None:
    result = CliRunner().invoke(
        schedule_benchmark, ["--scenario", "5", "--variant", "Nope", "--kubeconfig", "/kube.conf"]
    )

    assert result.exit_code != 0


def test_schedule_benchmark_requires_a_scenario() -> None:
    result = CliRunner().invoke(schedule_benchmark, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code != 0


def test_schedule_benchmark_playbook_failure_shows_ansible_output(tmp_path: Path) -> None:
    error = AnsiblePlaybookError("manage_orchestrator.yaml", 2, tmp_path, output="TASK [boom] fatal")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        result = CliRunner().invoke(schedule_benchmark, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Benchmark scheduling failed" in result.output
    assert "TASK [boom] fatal" in result.output
