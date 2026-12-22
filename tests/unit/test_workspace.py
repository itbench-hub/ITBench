"""Tests for the ITBench workspace layout."""

import json
import stat
import uuid

from datetime import UTC, datetime
from pathlib import Path

import pytest

from itbench.models.records import injection_record
from itbench.run import DEFAULT_RUN_ID, ITBenchRun
from itbench.workspace import (
    ITBenchInvocationsWorkspace,
    ITBenchJobWorkspace,
    ITBenchOrchestratorWorkspace,
    ITBenchPasswordsWorkspace,
    ITBenchRunsWorkspace,
    ITBenchTrialWorkspace,
    ITBenchWorkspace,
)

_TIME = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def _run(scenario: int = 0, run_id: uuid.UUID = DEFAULT_RUN_ID) -> ITBenchRun:
    return ITBenchRun(id=run_id, scenario=scenario)


def test_workspace_root_is_below_the_home_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    assert ITBenchWorkspace().root == tmp_path / ".itbench"
    assert ITBenchWorkspace().passwords.root == tmp_path / ".itbench" / "passwords"
    assert ITBenchWorkspace().orchestrator.directory == tmp_path / ".itbench" / "orchestrator"
    assert ITBenchWorkspace().runs.root == tmp_path / ".itbench" / "runs"


def test_workspace_root_follows_a_changed_home_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = ITBenchWorkspace()

    monkeypatch.setenv("HOME", str(tmp_path / "a"))
    first = workspace.root
    monkeypatch.setenv("HOME", str(tmp_path / "b"))

    assert first != workspace.root


def test_workspace_explicit_root_wins_over_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    assert ITBenchWorkspace(tmp_path / "explicit").root == tmp_path / "explicit"


def test_building_the_workspace_touches_nothing(tmp_path: Path) -> None:
    workspace = ITBenchWorkspace(tmp_path / "workspace")

    assert workspace.passwords.ansible_vault == tmp_path / "workspace" / "passwords" / "ansible-vault"
    assert workspace.orchestrator.directory == tmp_path / "workspace" / "orchestrator"
    assert workspace.runs.root == tmp_path / "workspace" / "runs"
    assert list(tmp_path.iterdir()) == []


def test_passwords_read_is_none_without_a_file(tmp_path: Path) -> None:
    assert ITBenchPasswordsWorkspace(tmp_path / "passwords").read_ansible_vault() is None


def test_passwords_create_writes_a_private_random_password(tmp_path: Path) -> None:
    passwords = ITBenchPasswordsWorkspace(tmp_path / "passwords")

    assert passwords.create_ansible_vault()

    assert passwords.ansible_vault.is_file()
    assert stat.S_IMODE(passwords.ansible_vault.stat().st_mode) == 0o600
    assert passwords.read_ansible_vault()
    assert len(passwords.read_ansible_vault() or "") >= 32


def test_passwords_create_keeps_an_existing_password(tmp_path: Path) -> None:
    passwords = ITBenchPasswordsWorkspace(tmp_path / "passwords")
    passwords.create_ansible_vault()
    existing = passwords.read_ansible_vault()

    assert not passwords.create_ansible_vault()

    assert passwords.read_ansible_vault() == existing


def test_passwords_create_replaces_an_existing_password_when_forced(tmp_path: Path) -> None:
    passwords = ITBenchPasswordsWorkspace(tmp_path / "passwords")
    passwords.create_ansible_vault()
    existing = passwords.read_ansible_vault()

    assert passwords.create_ansible_vault(force=True)

    assert passwords.read_ansible_vault() != existing


def test_passwords_read_strips_the_trailing_newline(tmp_path: Path) -> None:
    passwords = ITBenchPasswordsWorkspace(tmp_path)
    passwords.ansible_vault.write_text("secret\n", encoding="utf-8")

    assert passwords.read_ansible_vault() == "secret"


def test_invocations_workspace_paths(tmp_path: Path) -> None:
    invocations = ITBenchInvocationsWorkspace(tmp_path / "invocations")

    assert invocations.directory == tmp_path / "invocations"
    assert invocations.ansible_directory == tmp_path / "invocations" / ".ansible"
    assert invocations.invocations_directory == tmp_path / "invocations" / ".ansible" / "invocations"
    assert invocations.invocation_directory("abc") == tmp_path / "invocations" / ".ansible" / "invocations" / "abc"
    assert not invocations.directory.exists()


def test_invocations_workspace_ensure_creates_the_invocations_directory_only(tmp_path: Path) -> None:
    invocations = ITBenchInvocationsWorkspace(tmp_path / "invocations")

    assert invocations.ensure() == tmp_path / "invocations"

    assert invocations.invocations_directory.is_dir()
    assert sorted(path.name for path in invocations.directory.iterdir()) == [".ansible"]


def test_orchestrator_workspace_is_an_invocations_workspace(tmp_path: Path) -> None:
    orchestrator = ITBenchOrchestratorWorkspace(tmp_path / "orchestrator")

    assert isinstance(orchestrator, ITBenchInvocationsWorkspace)
    assert orchestrator.invocation_directory("abc") == tmp_path / "orchestrator" / ".ansible" / "invocations" / "abc"
    assert not hasattr(orchestrator, "artifacts_directory")


def test_trial_workspace_is_an_invocations_workspace(tmp_path: Path) -> None:
    assert isinstance(ITBenchTrialWorkspace(tmp_path / "1"), ITBenchInvocationsWorkspace)


def test_trial_workspace_paths(tmp_path: Path) -> None:
    trial = ITBenchTrialWorkspace(tmp_path / "1")

    assert trial.directory == tmp_path / "1"
    assert trial.ansible_directory == tmp_path / "1" / ".ansible"
    assert trial.invocations_directory == tmp_path / "1" / ".ansible" / "invocations"
    assert trial.passwords_directory == tmp_path / "1" / ".ansible" / "passwords"
    assert trial.artifacts_directory == tmp_path / "1" / "artifacts"
    assert trial.ground_truth_file == tmp_path / "1" / "ground-truth.yaml"

    assert trial.invocation_directory("abc") == tmp_path / "1" / ".ansible" / "invocations" / "abc"
    assert not trial.directory.exists()


def test_trial_workspace_ensure_creates_the_private_directories_and_the_artifacts(tmp_path: Path) -> None:
    trial = ITBenchTrialWorkspace(tmp_path / "1")

    assert trial.ensure() == tmp_path / "1"

    assert trial.invocations_directory.is_dir()
    assert trial.passwords_directory.is_dir()
    assert trial.artifacts_directory.is_dir()


def test_trial_workspace_fault_is_the_group_directory_of_the_record(tmp_path: Path) -> None:
    fault = ITBenchTrialWorkspace(tmp_path / "1").fault(2)

    assert fault.directory == tmp_path / "1" / "2-fault"
    assert fault.waiters(injection_record.WaiterPhase.PreInjection).directory == fault.directory / "pre-injection"
    assert fault.waiters(injection_record.WaiterPhase.PostInjection).directory == fault.directory / "post-injection"
    assert not fault.directory.exists()


def test_fault_workspace_names_a_job_by_its_index_and_id(tmp_path: Path) -> None:
    fault = ITBenchTrialWorkspace(tmp_path / "1").fault(0)

    assert (
        fault.job(1, "scaled-to-zero-kubernetes-workload").directory
        == fault.directory / "1-scaled-to-zero-kubernetes-workload"
    )


def test_fault_workspace_writes_the_summary_of_the_group(tmp_path: Path) -> None:
    fault = ITBenchTrialWorkspace(tmp_path / "1").fault(0)

    summary = injection_record.InjectionsSummary(
        started=_TIME,
        ended=_TIME,
        injections=injection_record.InjectionsSummaryData(
            count=1,
            random=injection_record.RandomSeed(seed=42),
        ),
    )
    fault.write_summary(summary)

    read = injection_record.InjectionsSummary.model_validate_json((fault.directory / "summary.json").read_text())
    assert read == summary


def test_waiter_workspace_names_a_job_by_its_index_and_id(tmp_path: Path) -> None:
    waiters = ITBenchTrialWorkspace(tmp_path / "1").fault(0).waiters(injection_record.WaiterPhase.PreInjection)

    assert waiters.job(3, "scale-kubernetes-workload").directory == waiters.directory / "3-scale-kubernetes-workload"


def test_waiter_workspace_writes_the_summary_of_the_phase(tmp_path: Path) -> None:
    waiters = ITBenchTrialWorkspace(tmp_path / "1").fault(0).waiters(injection_record.WaiterPhase.PostInjection)

    waiters.write_summary(injection_record.Summary(started=_TIME, ended=_TIME))

    summary = injection_record.Summary.model_validate_json((waiters.directory / "summary.json").read_text())
    assert summary == injection_record.Summary(started=_TIME, ended=_TIME)


def test_job_workspace_begin_writes_the_metadata_and_the_started_status(tmp_path: Path) -> None:
    job = ITBenchJobWorkspace(tmp_path / "0-pause-execution")
    waiter = injection_record.Waiter(id="pause-execution", index=0, phase=injection_record.WaiterPhase.PreInjection)

    job.begin(injection_record.WaiterMetadata(waiter=waiter), _TIME)

    metadata = json.loads((job.directory / "metadata.json").read_text())
    assert metadata == {"waiter": {"id": "pause-execution", "index": 0, "phase": "pre-injection"}}
    status = injection_record.Status.model_validate_json((job.directory / "0-status.json").read_text())
    assert status == injection_record.Status(status=injection_record.StatusType.Started, timestamp=_TIME)
    assert not (job.directory / "1-status.json").exists()


def test_job_workspace_end_writes_the_final_status(tmp_path: Path) -> None:
    job = ITBenchJobWorkspace(tmp_path / "0-pause-execution")
    waiter = injection_record.Waiter(id="pause-execution", index=0, phase=injection_record.WaiterPhase.PreInjection)
    job.begin(injection_record.WaiterMetadata(waiter=waiter), _TIME)

    job.end(injection_record.StatusType.Failed, _TIME)

    status = injection_record.Status.model_validate_json((job.directory / "1-status.json").read_text())
    assert status == injection_record.Status(status=injection_record.StatusType.Failed, timestamp=_TIME)


def test_trial_workspace_remove_deletes_the_trial(tmp_path: Path) -> None:
    trial = ITBenchTrialWorkspace(tmp_path / "1")
    trial.ensure()
    (trial.directory / "export").mkdir()

    assert trial.remove()
    assert not trial.directory.exists()
    assert not trial.remove()


def test_runs_directory_of_a_run(tmp_path: Path) -> None:
    runs = ITBenchRunsWorkspace(tmp_path / "runs")
    run_id = uuid.uuid4()

    assert runs.directory(_run(run_id=run_id)) == tmp_path / "runs" / str(run_id) / "0"
    assert runs.directory(_run(5, run_id)) == tmp_path / "runs" / str(run_id) / "5"


def test_runs_trial_workspace_is_below_the_run(tmp_path: Path) -> None:
    runs = ITBenchRunsWorkspace(tmp_path / "runs")
    trial = _run(5).trial(2)

    assert runs.trial(trial).directory == tmp_path / "runs" / str(DEFAULT_RUN_ID) / "5" / "2"
    assert not runs.trial(trial).directory.exists()


def test_runs_add_creates_the_directory(tmp_path: Path) -> None:
    runs = ITBenchRunsWorkspace(tmp_path / "runs")
    run = _run(5, uuid.uuid4())

    directory = runs.add(run)

    assert directory.is_dir()
    assert directory == tmp_path / "runs" / str(run.id) / "5"


def test_runs_remove_deletes_the_run_and_an_empty_id_directory(tmp_path: Path) -> None:
    runs = ITBenchRunsWorkspace(tmp_path / "runs")
    run_id = uuid.uuid4()
    first, second = _run(1, run_id), _run(0, run_id)
    runs.add(first)
    runs.add(second)

    assert runs.remove(first)
    assert not runs.directory(first).exists()
    assert (tmp_path / "runs" / str(run_id)).is_dir()

    assert runs.remove(second)
    assert not (tmp_path / "runs" / str(run_id)).exists()
    assert not runs.remove(second)


def test_runs_is_empty_without_a_workspace(tmp_path: Path) -> None:
    assert ITBenchRunsWorkspace(tmp_path / "runs").runs() == []


def test_runs_lists_runs_by_id_and_scenario(tmp_path: Path) -> None:
    runs_workspace = ITBenchRunsWorkspace(tmp_path / "runs")
    first, second = sorted([uuid.uuid4(), uuid.uuid4()])
    runs = tmp_path / "runs"
    for path in (runs / str(second) / "0", runs / str(first) / "7", runs / str(first) / "0"):
        path.mkdir(parents=True)
    (runs / "not-a-uuid").mkdir()
    (runs / str(first) / "other").mkdir()
    (runs / str(second) / "file").write_text("x", encoding="utf-8")
    (runs / str(uuid.uuid4())).write_text("a file", encoding="utf-8")

    assert [(run.id, run.scenario) for run in runs_workspace.runs()] == [(first, 0), (first, 7), (second, 0)]


def test_runs_trials_are_listed_in_order_and_skip_other_names(tmp_path: Path) -> None:
    runs = ITBenchRunsWorkspace(tmp_path / "runs")
    run = _run(5)
    for name in ("10", "2", "notes"):
        (runs.directory(run) / name).mkdir(parents=True)
    (runs.directory(run) / "3").write_text("a file", encoding="utf-8")

    assert [trial.number for trial in runs.trials(run)] == [2, 10]


def test_runs_trials_is_empty_for_a_missing_run(tmp_path: Path) -> None:
    assert ITBenchRunsWorkspace(tmp_path / "runs").trials(_run()) == []


def test_runs_next_trial_follows_the_last_one(tmp_path: Path) -> None:
    runs = ITBenchRunsWorkspace(tmp_path / "runs")
    run = _run()

    assert runs.next_trial(run).number == 1

    for name in ("1", "4"):
        (runs.directory(run) / name).mkdir(parents=True)

    assert runs.next_trial(run).number == 5
    assert not runs.trial(runs.next_trial(run)).directory.exists()
