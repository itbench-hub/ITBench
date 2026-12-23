"""Tests for the inject faults CLI command."""

import threading
import time
import uuid

from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError, AnsibleRunnerStatus
from itbench.cli.commands.inject.faults import inject_faults
from itbench.repository import ITBenchRepository
from itbench.run import ITBenchRun

_FAULTS = ["scaled-to-zero-kubernetes-workload", "corrupted-kubernetes-secret-credentials"]
_ENVIRONMENT = {"applications": [{"id": "opentelemetry-demo"}]}
_TARGETS = [
    {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}},
    {"application": "opentelemetry-demo", "kubernetes": {"kind": "Secret", "name": "valkey-credentials"}},
]


@pytest.fixture
def repository(library_root: Path) -> ITBenchRepository:
    return ITBenchRepository(library_root)


def _write_scenario(repo: ITBenchRepository, scenario_id: int, fault_groups: int) -> None:
    scenario_dir = repo.library / "scenarios" / str(scenario_id)
    scenario_dir.mkdir(parents=True)
    faults = [
        {
            "injections": [{"id": _FAULTS[i], "targets": [_TARGETS[i]]}],
            "waitFor": {
                "preInjection": [{"id": "pause-execution", "seconds": i + 1}],
                "postInjection": [{"id": "pause-execution", "seconds": i + 11}],
            },
        }
        for i in range(fault_groups)
    ]
    (scenario_dir / "scenario.yaml").write_text(
        yaml.dump({"environment": _ENVIRONMENT, "faults": faults}), encoding="utf-8"
    )


def _injections(invocations: list[AnsibleRunnerInvocation]) -> list[AnsibleRunnerInvocation]:
    return [i for i in invocations if i.playbook == "execute_injection.yaml"]


def _waiters(invocations: list[AnsibleRunnerInvocation]) -> list[AnsibleRunnerInvocation]:
    return [i for i in invocations if i.playbook == "execute_waiter.yaml"]


def test_inject_faults_injects_every_group(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Faults injected successfully" in result.output
    # Each group runs its pre waiter, its injections and its post waiter, one playbook run each.
    assert mock_run.call_count == 6
    invocations = [c.args[0] for c in mock_run.call_args_list]
    injections = _injections(invocations)
    assert sorted(i.extra_vars["faults_injection_task"]["id"] for i in injections) == sorted(_FAULTS)
    assert len(_waiters(invocations)) == 4
    for invocation in injections:
        assert invocation.tags == ("inject",)
    for invocation in invocations:
        assert invocation.kubeconfig == "/kube.conf"


def test_inject_faults_runs_the_waiters_of_a_group_around_its_injections(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    invocations = [c.args[0] for c in mock_run.call_args_list]
    assert [i.playbook for i in invocations] == ["execute_waiter.yaml", "execute_injection.yaml", "execute_waiter.yaml"]
    pre, _, post = invocations
    assert pre.extra_vars["waiters_task"] == {"id": "pause-execution", "seconds": 1}
    assert post.extra_vars["waiters_task"] == {"id": "pause-execution", "seconds": 11}
    assert pre.extra_vars["waiters_record_directory"].endswith("0-fault/pre-injection/0-pause-execution")
    assert post.extra_vars["waiters_record_directory"].endswith("0-fault/post-injection/0-pause-execution")


def test_inject_faults_injects_into_the_selected_trial(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)
    run_id = uuid.uuid4()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            inject_faults,
            ["--run", str(run_id), "--scenario", "5", "--trial", "3", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    assert [c.args[0].trial for c in mock_run.call_args_list] == [ITBenchRun(run_id, 5).trial(3)] * 6


def test_inject_faults_reads_the_trial_from_the_environment(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)
    run_id = uuid.uuid4()
    env = {"ITBENCH_RUN_ID": str(run_id), "ITBENCH_SCENARIO": "5", "ITBENCH_TRIAL": "2", "KUBECONFIG": "/kube.conf"}

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, [], env=env)

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].trial == ITBenchRun(run_id, 5).trial(2)


def test_inject_faults_defaults_missing_wait_for(repository: ITBenchRepository) -> None:
    scenario_dir = repository.library / "scenarios" / "5"
    scenario_dir.mkdir(parents=True)
    injection = {"id": _FAULTS[0], "targets": [_TARGETS[0]]}
    scenario = {"environment": _ENVIRONMENT, "faults": [{"injections": [injection]}]}
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    mock_run.assert_called_once()
    assert mock_run.call_args.args[0].extra_vars["faults_injection_task"]["id"] == _FAULTS[0]
    assert mock_run.call_args.args[0].extra_vars["faults_injection_group"] == 0


def test_inject_faults_passes_seed_option(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(
            inject_faults,
            ["--scenario", "5", "--kubeconfig", "/kube.conf", "--seed", "42"],
        )

    assert result.exit_code == 0
    invocations = [c.args[0] for c in mock_run.call_args_list]
    injections = _injections(invocations)
    assert len(injections) == 1
    assert injections[0].extra_vars["faults_random_injection_seed"] == f"42-0-0-{_FAULTS[0]}"


def test_inject_faults_reads_seed_from_environment(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)
    env = {
        "ITBENCH_SCENARIO": "5",
        "KUBECONFIG": "/kube.conf",
        "ITBENCH_FAULT_INJECTION_SEED": "123",
    }

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, [], env=env)

    assert result.exit_code == 0
    invocations = [c.args[0] for c in mock_run.call_args_list]
    injections = _injections(invocations)
    assert len(injections) == 1
    assert injections[0].extra_vars["faults_random_injection_seed"] == f"123-0-0-{_FAULTS[0]}"


def test_inject_faults_resolves_the_targets_of_the_scenario(repository: ITBenchRepository) -> None:
    scenario_dir = repository.library / "scenarios" / "5"
    scenario_dir.mkdir(parents=True)
    target = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}}
    scenario = {
        "environment": {"applications": [{"id": "opentelemetry-demo"}]},
        "faults": [{"injections": [{"id": _FAULTS[0], "targets": [target]}]}],
    }
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")
    (scenario_dir / "extra_variables.yaml").write_text(
        yaml.dump({"applications_opentelemetry_demo_namespace": "custom"}), encoding="utf-8"
    )

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].extra_vars["faults_injection_task"] == {
        "id": _FAULTS[0],
        "targets": [
            {"kubernetes": {"apiVersion": "apps/v1", "kind": "Deployment", "name": "email", "namespace": "custom"}}
        ],
    }


def test_inject_faults_reports_a_target_that_cannot_be_resolved(repository: ITBenchRepository) -> None:
    scenario_dir = repository.library / "scenarios" / "5"
    scenario_dir.mkdir(parents=True)
    target = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}}
    scenario = {"environment": {}, "faults": [{"injections": [{"id": _FAULTS[0], "targets": [target]}]}]}
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "declared in the scenario" in result.output
    mock_run.assert_not_called()


def test_inject_faults_reports_failed_group(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)
    error = AnsibleRunnerInvocationError("execute_injection.yaml", 2, repository.root)

    def run(
        self: AnsibleRunnerInvocation, verbose: bool = False, cancel_callback: Callable[[], bool] | None = None
    ) -> None:
        if self.playbook == "execute_injection.yaml" and self.extra_vars["faults_injection_group"] == 1:
            raise error

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=run):
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Fault group 1 failed in injection 0 (corrupted-kubernetes-secret-credentials)" in result.output
    assert "Fault group 0 failed" not in result.output


def test_inject_faults_a_failed_pre_waiter_stops_the_group_before_its_injections(
    repository: ITBenchRepository,
) -> None:
    _write_scenario(repository, 5, fault_groups=1)
    error = AnsibleRunnerInvocationError("execute_waiter.yaml", 2, repository.root)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Fault group 0 failed in pre-injection waiter 0 (pause-execution)" in result.output
    mock_run.assert_called_once()


def test_inject_faults_exits_130_when_a_job_is_cancelled(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)
    error = AnsibleRunnerInvocationError(
        "execute_waiter.yaml", 254, repository.root, status=AnsibleRunnerStatus.Canceled
    )

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 130
    assert "Fault injection was interrupted" in result.output
    assert "failed" not in result.output
    mock_run.assert_called_once()


def test_inject_faults_cancels_the_running_jobs_on_keyboard_interrupt(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)
    cancelled = AnsibleRunnerInvocationError(
        "execute_waiter.yaml", 254, repository.root, status=AnsibleRunnerStatus.Canceled
    )

    started = threading.Event()

    def run(
        self: AnsibleRunnerInvocation, verbose: bool = False, cancel_callback: Callable[[], bool] | None = None
    ) -> None:
        assert cancel_callback is not None
        started.set()
        deadline = time.monotonic() + 5
        while not cancel_callback() and time.monotonic() < deadline:
            time.sleep(0.01)
        raise cancelled

    original_result = Future.result
    interrupted = []

    def result(self: Future[object], timeout: float | None = None) -> object:
        # The first wait of the main thread is interrupted, as Ctrl-C does, once a job runs.
        if not interrupted:
            interrupted.append(True)
            assert started.wait(5)
            raise KeyboardInterrupt
        return original_result(self, timeout)

    with (
        patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=run) as mock_run,
        patch.object(Future, "result", result),
    ):
        result_ = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result_.exit_code == 130
    assert "Fault injection was interrupted" in result_.output
    mock_run.assert_called_once()


def test_inject_faults_unknown_scenario(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "99", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "not found" in result.output
    mock_run.assert_not_called()


def test_inject_faults_scenario_without_faults(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=0)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "nothing to inject" in result.output
    mock_run.assert_not_called()


@pytest.mark.parametrize("args", [["--kubeconfig", "/kube.conf"], ["--scenario", "63"]])
def test_inject_faults_requires_scenario_and_kubeconfig(args: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBECONFIG", raising=False)

    result = CliRunner().invoke(inject_faults, args)

    assert result.exit_code == 2
