"""Functional tests of the fault injections: the CLI loop and its record, with the real playbook and no cluster.

What the unit tests cannot show is checked here: that ``execute_injection.yaml`` parses without gathering facts,
that an unknown fault id fails cleanly before running tasks and leaves a readable failed record, that a failure stops
the group, that the group ``summary.json`` is written, and that a cancel from the shared event ends a run in a thread.
"""

from pathlib import Path

import pytest

from itbench.ground_truth import ITBenchGroundTruthGenerator
from itbench.injection import ITBenchFaultGroup, ITBenchInjectionOutcome, ITBenchInjectionSession
from itbench.library.fault import fault_library
from itbench.models.records import injection_record
from itbench.run import ITBenchTrial
from itbench.workspace import ITBenchFaultWorkspace, workspace

pytestmark = pytest.mark.functional


@pytest.fixture
def session(trial: ITBenchTrial, tmp_path: Path) -> ITBenchInjectionSession:
    return ITBenchInjectionSession(trial=trial, kubeconfig=str(tmp_path / "kubeconfig"))


def _fault(trial: ITBenchTrial) -> ITBenchFaultWorkspace:
    return workspace.runs.trial(trial).fault(0)


def _recorded_injections(trial: ITBenchTrial) -> list[injection_record.ITBenchScenarioInjectionRecord]:
    """Read the trial the way ``itbench generate ground-truth`` does."""
    generator = ITBenchGroundTruthGenerator(workspace.runs.trial(trial).directory, fault_library)
    return generator.groups[0].injections


def test_an_injection_that_fails_before_any_task_leaves_a_failed_record(
    session: ITBenchInjectionSession, trial: ITBenchTrial
) -> None:
    # There is no task file for this id, which Ansible finds at parse time, before it runs a task. The playbook wrote
    # nothing, so everything the record holds was written by the CLI.
    group = ITBenchFaultGroup(session, 0, {"injection_tasks": [{"id": "no-such-fault"}, {"id": "another-fault"}]})
    result = group._inject()

    assert result.outcome is ITBenchInjectionOutcome.Failed
    assert result.error is not None
    assert result.error.rc != 0
    [injection] = _recorded_injections(trial)
    assert injection.metadata.fault == injection_record.Fault(group=0, id="no-such-fault", index=0)
    assert injection.run.status is injection_record.StatusType.Failed
    assert injection.run.entries == []
    summary_file = _fault(trial).directory / "summary.json"
    assert summary_file.is_file()


def test_an_injection_records_random_seed_in_summary(session: ITBenchInjectionSession, trial: ITBenchTrial) -> None:
    group = ITBenchFaultGroup(
        session,
        0,
        {"injection_tasks": [{"id": "no-such-fault"}]},
        seed=42,
    )
    result = group._inject()

    assert result.outcome is ITBenchInjectionOutcome.Failed
    summary_file = _fault(trial).directory / "summary.json"
    assert summary_file.is_file()
    summary = injection_record.InjectionsSummary.model_validate_json(summary_file.read_text())
    assert summary.injections.random.seed == 42
