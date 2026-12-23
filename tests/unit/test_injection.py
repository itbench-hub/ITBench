"""Tests for itbench.injection."""

import json

from pathlib import Path
from unittest.mock import patch

import pytest

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError, AnsibleRunnerStatus
from itbench.injection import (
    ITBenchFaultGroup,
    ITBenchInjectionOutcome,
    ITBenchInjectionSession,
    ITBenchWaiterPhase,
)
from itbench.models.records import injection_record
from itbench.run import ITBenchRun
from itbench.workspace import ITBenchFaultWorkspace, workspace

_PRE = injection_record.WaiterPhase.PreInjection
_POST = injection_record.WaiterPhase.PostInjection
_PAUSE = {"id": "pause-execution", "seconds": 1}
_SCALE = {"id": "scale-kubernetes-workload", "replicas": 0}
_FAULT = {"id": "scaled-to-zero-kubernetes-workload"}
_OTHER_FAULT = {"id": "corrupted-kubernetes-secret-credentials"}


@pytest.fixture
def session() -> ITBenchInjectionSession:
    return ITBenchInjectionSession(trial=ITBenchRun.new(5).trial(), kubeconfig="/kube.conf")


def _fault(session: ITBenchInjectionSession, group: int = 0) -> ITBenchFaultWorkspace:
    return workspace.runs.trial(session.trial).fault(group)


def _error(
    status: AnsibleRunnerStatus, tmp_path: Path, playbook: str = "execute_waiter.yaml"
) -> AnsibleRunnerInvocationError:
    rc = 254 if status is AnsibleRunnerStatus.Canceled else 2
    return AnsibleRunnerInvocationError(playbook, rc, tmp_path, status=status)


def _json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_completed_waiter_is_recorded_from_start_to_end(session: ITBenchInjectionSession) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE])

    assert result.outcome is ITBenchInjectionOutcome.Completed
    directory = _fault(session).waiters(_PRE).directory
    job = directory / "0-pause-execution"
    assert _json(job / "metadata.json") == {"waiter": {"id": "pause-execution", "index": 0, "phase": "pre-injection"}}
    assert _json(job / "0-status.json")["status"] == "started"
    assert _json(job / "1-status.json")["status"] == "completed"
    summary = injection_record.Summary.model_validate_json((directory / "summary.json").read_text())
    assert summary.started <= summary.ended
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "execute_waiter.yaml"
    assert invocation.tags == ()
    assert invocation.kubeconfig == "/kube.conf"
    assert invocation.extra_vars == {"waiters_task": _PAUSE, "waiters_record_directory": str(job)}


def test_a_waiter_is_run_with_the_cancel_flag_of_the_session(session: ITBenchInjectionSession) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE])

    assert mock_run.call_args.kwargs["cancel_callback"] == session.cancel.is_set


def test_the_waiters_of_a_phase_run_in_order_and_are_indexed(session: ITBenchInjectionSession) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchWaiterPhase(session, 1, _POST).run([_PAUSE, _SCALE])

    assert result.completed
    assert [c.args[0].extra_vars["waiters_task"] for c in mock_run.call_args_list] == [_PAUSE, _SCALE]
    directory = _fault(session, 1).waiters(_POST).directory
    assert sorted(path.name for path in directory.iterdir()) == [
        "0-pause-execution",
        "1-scale-kubernetes-workload",
        "summary.json",
    ]
    assert _json(directory / "1-scale-kubernetes-workload" / "metadata.json")["waiter"] == {
        "id": "scale-kubernetes-workload",
        "index": 1,
        "phase": "post-injection",
    }


def test_a_phase_without_waiters_leaves_no_record(session: ITBenchInjectionSession) -> None:
    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchWaiterPhase(session, 0, _PRE).run([])

    assert result.completed
    mock_run.assert_not_called()
    assert not _fault(session).directory.exists()


@pytest.mark.parametrize("status", [AnsibleRunnerStatus.Failed, AnsibleRunnerStatus.Timeout])
def test_a_failed_waiter_is_recorded_failed_and_stops_the_phase(
    session: ITBenchInjectionSession, status: AnsibleRunnerStatus, tmp_path: Path
) -> None:
    error = _error(status, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run:
        result = ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE, _SCALE])

    assert result.outcome is ITBenchInjectionOutcome.Failed
    assert result.error is error
    assert "pre-injection waiter 0 (pause-execution)" in result.description
    assert mock_run.call_count == 1
    directory = _fault(session).waiters(_PRE).directory
    assert _json(directory / "0-pause-execution" / "1-status.json")["status"] == "failed"
    assert not (directory / "1-scale-kubernetes-workload").exists()
    assert (directory / "summary.json").is_file()


def test_a_waiter_that_fails_before_any_task_still_has_a_readable_record(
    session: ITBenchInjectionSession, tmp_path: Path
) -> None:
    error = _error(AnsibleRunnerStatus.Failed, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error):
        ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE])

    job = _fault(session).waiters(_PRE).job(0, "pause-execution").directory
    assert sorted(path.name for path in job.iterdir()) == ["0-status.json", "1-status.json", "metadata.json"]
    injection_record.Status.model_validate_json((job / "0-status.json").read_text())
    injection_record.WaiterMetadata.model_validate_json((job / "metadata.json").read_text())


def test_a_cancelled_waiter_stays_started_and_stops_the_phase(session: ITBenchInjectionSession, tmp_path: Path) -> None:
    error = _error(AnsibleRunnerStatus.Canceled, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run:
        result = ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE, _SCALE])

    assert result.outcome is ITBenchInjectionOutcome.Canceled
    assert mock_run.call_count == 1
    directory = _fault(session).waiters(_PRE).directory
    assert _json(directory / "0-pause-execution" / "0-status.json")["status"] == "started"
    assert not (directory / "0-pause-execution" / "1-status.json").exists()
    assert (directory / "summary.json").is_file()


def test_no_waiter_starts_once_the_session_is_cancelled(session: ITBenchInjectionSession) -> None:
    session.cancel.set()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE])

    assert result.outcome is ITBenchInjectionOutcome.Canceled
    mock_run.assert_not_called()
    assert (_fault(session).waiters(_PRE).directory / "summary.json").is_file()


def test_an_error_of_this_process_records_failed_and_is_raised(session: ITBenchInjectionSession) -> None:
    with (
        patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=OSError("disk full")),
        pytest.raises(OSError, match="disk full"),
    ):
        ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE])

    directory = _fault(session).waiters(_PRE).directory
    assert _json(directory / "0-pause-execution" / "1-status.json")["status"] == "failed"
    assert (directory / "summary.json").is_file()


def _group_variables(
    pre: list[dict[str, object]],
    post: list[dict[str, object]],
    injections: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "injection_group": 4,
        "injection_tasks": injections if injections is not None else [_FAULT],
        "pre_injection_tasks": pre,
        "post_injection_tasks": post,
    }


def test_a_group_runs_the_pre_waiters_then_the_injections_then_the_post_waiters(
    session: ITBenchInjectionSession,
) -> None:
    variables = _group_variables([_PAUSE], [_SCALE])

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchFaultGroup(session, 4, variables).run()

    assert result.completed
    invocations = [c.args[0] for c in mock_run.call_args_list]
    assert [i.playbook for i in invocations] == ["execute_waiter.yaml", "execute_injection.yaml", "execute_waiter.yaml"]
    assert invocations[1].extra_vars == {
        "faults_injection_group": 4,
        "faults_injection_task": _FAULT,
        "injection_task": _FAULT,
        "faults_record_directory": {"path": str(_fault(session, 4).directory / "0-scaled-to-zero-kubernetes-workload")},
    }
    assert invocations[1].tags == ("inject",)
    assert invocations[1].kubeconfig == "/kube.conf"
    assert invocations[2].extra_vars["waiters_task"] == _SCALE
    assert (_fault(session, 4).waiters(_PRE).directory / "0-pause-execution").is_dir()
    assert (_fault(session, 4).directory / "0-scaled-to-zero-kubernetes-workload").is_dir()
    assert (_fault(session, 4).waiters(_POST).directory / "0-scale-kubernetes-workload").is_dir()
    summary = injection_record.Summary.model_validate_json((_fault(session, 4).directory / "summary.json").read_text())
    assert summary.started <= summary.ended


def test_the_injections_of_a_group_run_in_order_and_are_indexed(session: ITBenchInjectionSession) -> None:
    variables = _group_variables([], [], [_FAULT, _OTHER_FAULT])

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchFaultGroup(session, 4, variables).run()

    assert result.completed
    invocations = [c.args[0] for c in mock_run.call_args_list]
    assert [i.playbook for i in invocations] == ["execute_injection.yaml", "execute_injection.yaml"]
    assert [i.extra_vars["faults_injection_task"] for i in invocations] == [_FAULT, _OTHER_FAULT]
    directory = _fault(session, 4).directory
    assert sorted(p.name for p in directory.iterdir() if p.is_dir()) == [
        "0-scaled-to-zero-kubernetes-workload",
        "1-corrupted-kubernetes-secret-credentials",
    ]
    assert _json(directory / "1-corrupted-kubernetes-secret-credentials" / "metadata.json")["fault"] == {
        "group": 4,
        "id": "corrupted-kubernetes-secret-credentials",
        "index": 1,
    }


def test_a_failed_pre_waiter_stops_the_injections(session: ITBenchInjectionSession, tmp_path: Path) -> None:
    error = _error(AnsibleRunnerStatus.Failed, tmp_path)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run:
        result = ITBenchFaultGroup(session, 4, _group_variables([_PAUSE], [_SCALE])).run()

    assert result.outcome is ITBenchInjectionOutcome.Failed
    assert [c.args[0].playbook for c in mock_run.call_args_list] == ["execute_waiter.yaml"]


def test_a_failed_injection_stops_the_post_waiters(session: ITBenchInjectionSession, tmp_path: Path) -> None:
    error = _error(AnsibleRunnerStatus.Failed, tmp_path, playbook="execute_injection.yaml")

    def run(self: AnsibleRunnerInvocation, verbose: bool = False, cancel_callback: object = None) -> None:
        if self.playbook == "execute_injection.yaml":
            raise error

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=run) as mock_run:
        result = ITBenchFaultGroup(session, 4, _group_variables([_PAUSE], [_SCALE])).run()

    assert result.outcome is ITBenchInjectionOutcome.Failed
    assert result.error is error
    assert result.description == "injection 0 (scaled-to-zero-kubernetes-workload)"
    assert [c.args[0].playbook for c in mock_run.call_args_list] == ["execute_waiter.yaml", "execute_injection.yaml"]
    directory = _fault(session, 4).directory
    assert _json(directory / "0-scaled-to-zero-kubernetes-workload" / "1-status.json")["status"] == "failed"
    assert (directory / "summary.json").is_file()


def test_a_failed_injection_stops_subsequent_injections(session: ITBenchInjectionSession, tmp_path: Path) -> None:
    error = _error(AnsibleRunnerStatus.Failed, tmp_path, playbook="execute_injection.yaml")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run:
        result = ITBenchFaultGroup(session, 4, _group_variables([], [], [_FAULT, _OTHER_FAULT])).run()

    assert result.outcome is ITBenchInjectionOutcome.Failed
    assert mock_run.call_count == 1
    directory = _fault(session, 4).directory
    assert (directory / "0-scaled-to-zero-kubernetes-workload" / "1-status.json").is_file()
    assert not (directory / "1-corrupted-kubernetes-secret-credentials").exists()
    assert (directory / "summary.json").is_file()


def test_a_cancelled_session_does_not_inject(session: ITBenchInjectionSession) -> None:
    session.cancel.set()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchFaultGroup(session, 4, _group_variables([], [_SCALE])).run()

    assert result.outcome is ITBenchInjectionOutcome.Canceled
    mock_run.assert_not_called()


def test_a_group_with_seed_passes_random_injection_seed(session: ITBenchInjectionSession) -> None:
    variables = _group_variables([], [], [_FAULT])

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchFaultGroup(session, 4, variables, seed=42).run()

    assert result.completed
    invocation = mock_run.call_args.args[0]
    assert invocation.extra_vars["faults_random_injection_seed"] == f"42-4-0-{_FAULT['id']}"
    summary = injection_record.InjectionsSummary.model_validate_json(
        (_fault(session, 4).directory / "summary.json").read_text()
    )
    assert summary.injections.random.seed == 42


def test_a_group_reads_seed_from_environment_when_not_passed(
    session: ITBenchInjectionSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ITBENCH_FAULT_INJECTION_SEED", "99")
    variables = _group_variables([], [], [_FAULT])

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchFaultGroup(session, 4, variables).run()

    assert result.completed
    invocation = mock_run.call_args.args[0]
    assert invocation.extra_vars["faults_random_injection_seed"] == f"99-4-0-{_FAULT['id']}"
    summary = injection_record.InjectionsSummary.model_validate_json(
        (_fault(session, 4).directory / "summary.json").read_text()
    )
    assert summary.injections.random.seed == 99


def test_a_group_without_seed_omits_random_injection_seed(
    session: ITBenchInjectionSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ITBENCH_FAULT_INJECTION_SEED", raising=False)
    variables = _group_variables([], [], [_FAULT])

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = ITBenchFaultGroup(session, 4, variables).run()

    assert result.completed
    invocation = mock_run.call_args.args[0]
    assert "faults_random_injection_seed" not in invocation.extra_vars
    summary = injection_record.InjectionsSummary.model_validate_json(
        (_fault(session, 4).directory / "summary.json").read_text()
    )
    assert summary.injections.random.seed is None


def test_each_injection_derives_its_own_seed_from_the_run_seed(session: ITBenchInjectionSession) -> None:
    variables = _group_variables([], [], [_FAULT, _FAULT])

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        first = ITBenchFaultGroup(session, 4, variables, seed=42)
        result = first.run()
        other_group = ITBenchFaultGroup(session, 5, variables, seed=42)
        other_result = other_group.run()

    assert result.completed
    assert other_result.completed
    seeds = [c.args[0].extra_vars["faults_random_injection_seed"] for c in mock_run.call_args_list]
    fault_id = _FAULT["id"]
    assert seeds == [f"42-4-0-{fault_id}", f"42-4-1-{fault_id}", f"42-5-0-{fault_id}", f"42-5-1-{fault_id}"]
