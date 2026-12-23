"""Functional tests of the waiters: the CLI loop and its record, with the real playbook and no cluster.

The pause waiter needs no cluster, so these tests run the same classes ``itbench inject faults`` runs for the waiters of
a group, with the real ``ansible_runner``, ``execute_waiter.yaml`` and the ``waiters`` role. What the unit tests cannot
show is checked here: that the playbook parses without gathering facts, that a waiter file named by an extra variable
resolves, that a failure before the first task still leaves a readable record, and that a cancel from the shared event
ends a run in a thread. The record is read back with the reader that ``itbench generate ground-truth`` uses.
"""

import time

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from itbench.ground_truth import ITBenchGroundTruthGenerator
from itbench.injection import ITBenchInjectionOutcome, ITBenchInjectionSession, ITBenchWaiterPhase
from itbench.library.fault import fault_library
from itbench.models.records import injection_record
from itbench.run import ITBenchTrial
from itbench.workspace import ITBenchFaultWorkspace, workspace

pytestmark = pytest.mark.functional

_PRE = injection_record.WaiterPhase.PreInjection
_PAUSE = {"id": "pause-execution", "seconds": 1}


@pytest.fixture
def session(trial: ITBenchTrial, tmp_path: Path) -> ITBenchInjectionSession:
    # The pause waiter does not touch a cluster, so the kubeconfig is never read.
    return ITBenchInjectionSession(trial=trial, kubeconfig=str(tmp_path / "kubeconfig"))


def _fault(trial: ITBenchTrial) -> ITBenchFaultWorkspace:
    return workspace.runs.trial(trial).fault(0)


def _recorded_waiters(trial: ITBenchTrial) -> list[injection_record.RecordedWaiter]:
    """Read the trial the way ``itbench generate ground-truth`` does."""
    generator = ITBenchGroundTruthGenerator(workspace.runs.trial(trial).directory, fault_library)
    return generator.groups[0].waiters


def test_a_waiter_runs_and_leaves_a_record_that_ground_truth_reads(
    session: ITBenchInjectionSession, trial: ITBenchTrial
) -> None:
    result = ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE])

    assert result.outcome is ITBenchInjectionOutcome.Completed
    [waiter] = _recorded_waiters(trial)
    assert waiter.metadata.waiter == injection_record.Waiter(id="pause-execution", index=0, phase=_PRE)
    assert waiter.run.status is injection_record.StatusType.Completed
    assert waiter.run.ended is not None
    assert waiter.run.ended > waiter.run.started
    # The pause changes no object, so it writes no entry.
    assert waiter.run.entries == []


def test_the_waiters_of_a_phase_run_in_order(session: ITBenchInjectionSession, trial: ITBenchTrial) -> None:
    result = ITBenchWaiterPhase(session, 0, _PRE).run([_PAUSE, {"id": "pause-execution", "seconds": 2}])

    assert result.completed
    first, second = _recorded_waiters(trial)
    assert [first.metadata.waiter.index, second.metadata.waiter.index] == [0, 1]
    assert first.run.ended is not None
    assert first.run.ended <= second.run.started


def test_a_waiter_that_fails_before_any_task_leaves_a_failed_record(
    session: ITBenchInjectionSession, trial: ITBenchTrial
) -> None:
    # There is no task file for this id, which Ansible finds at parse time, before it runs a task. The playbook wrote
    # nothing, so everything the record holds was written by the CLI.
    result = ITBenchWaiterPhase(session, 0, _PRE).run([{"id": "no-such-waiter"}, _PAUSE])

    assert result.outcome is ITBenchInjectionOutcome.Failed
    assert result.error is not None
    assert result.error.rc != 0
    [waiter] = _recorded_waiters(trial)
    assert waiter.metadata.waiter.id == "no-such-waiter"
    assert waiter.run.status is injection_record.StatusType.Failed
    assert waiter.run.entries == []
    assert (_fault(trial).waiters(_PRE).directory / "summary.json").is_file()


def test_a_cancel_from_another_thread_ends_the_run_and_leaves_it_started(
    session: ITBenchInjectionSession, trial: ITBenchTrial
) -> None:
    # The groups of `itbench inject faults` run in threads, where ansible_runner installs no signal handler, so the
    # shared event is the only way to cancel. Ctrl-C sets it.
    phase = ITBenchWaiterPhase(session, 0, _PRE)
    started_file = _fault(trial).waiters(_PRE).job(0, "pause-execution").directory / "0-status.json"
    began = time.monotonic()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(phase.run, [{"id": "pause-execution", "seconds": 120}])
        deadline = began + 30
        while not started_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(2)  # let Ansible start the pause
        session.cancel.set()
        result = future.result(timeout=60)

    assert result.outcome is ITBenchInjectionOutcome.Canceled
    assert time.monotonic() - began < 100
    [waiter] = _recorded_waiters(trial)
    assert waiter.run.status is injection_record.StatusType.Started
    assert waiter.run.ended is None
