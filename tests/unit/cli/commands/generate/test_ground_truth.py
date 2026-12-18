"""Tests for the generate ground-truth CLI command."""

import csv
import gzip
import json
import uuid

from pathlib import Path
from typing import Any

import pytest
import yaml

from click.testing import CliRunner

from itbench.cli.commands.generate.ground_truth import generate_ground_truth_command
from itbench.ground_truth import SNAPSHOTS_DIRECTORY, TOPOLOGY_FILE
from itbench.models.records.ground_truth import ITBenchScenarioGroundTruth
from itbench.run import ITBenchRun
from itbench.workspace import workspace

SNAPSHOT = "2026-12-09T15-46-17.000000"
BEFORE = "2026-12-09 15:15:47.53 +0000 UTC"
AFTER = "2026-12-09 15:36:21.2 +0000 UTC"
FAULT_ID = "scaled-to-zero-kubernetes-workload"
CHECKOUT = {"apiVersion": "apps/v1", "kind": "Deployment", "name": "checkout", "namespace": "otel-demo"}


def _deployment(replicas: int) -> dict[str, Any]:
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "checkout", "namespace": "otel-demo"},
        "spec": {"replicas": replicas},
    }


def _write_json(path: Path, content: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding="utf-8")


def _write_injection(root: Path, entry: dict[str, Any] | None, fault_id: str = FAULT_ID, *, end: bool = True) -> None:
    directory = root / "0-fault" / f"0-{fault_id}"
    _write_json(
        root / "0-fault" / "summary.json",
        {"started": "2026-12-09T15:36:18Z", "ended": "2026-12-09T15:36:40Z"},
    )
    _write_json(
        directory / "metadata.json",
        {"fault": {"group": 0, "id": fault_id, "index": 0}, "targets": [{"kubernetes": CHECKOUT}]},
    )
    _write_json(directory / "0-status.json", {"status": "started", "timestamp": "2026-12-09T15:36:18Z"})
    if end:
        _write_json(directory / "1-status.json", {"status": "completed", "timestamp": "2026-12-09T15:36:21Z"})
    if entry:
        _write_json(directory / "1-entry.json", entry)


def _write_topology(root: Path, rows: list[tuple[str, str, dict[str, Any]]]) -> None:
    directory = root / SNAPSHOTS_DIRECTORY / SNAPSHOT
    directory.mkdir(parents=True, exist_ok=True)
    with gzip.open(directory / TOPOLOGY_FILE, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["Timestamp", "Body"], delimiter="\t")
        writer.writeheader()
        for time, row_type, obj in rows:
            writer.writerow({"Timestamp": time, "Body": json.dumps({"object": obj, "type": row_type})})


def _scaled_checkout_entry() -> dict[str, Any]:
    return {
        "action": {"completed": "2026-12-09T15:36:20Z", "paths": ["$.spec.replicas"], "type": "modified"},
        "object": CHECKOUT,
        "root_cause": True,
    }


def _export_scaled_checkout(root: Path, *, end: bool = True) -> None:
    _write_injection(root, _scaled_checkout_entry(), end=end)
    _write_topology(root, [(BEFORE, "ADDED", _deployment(1)), (AFTER, "MODIFIED", _deployment(0))])


def _load(path: Path) -> ITBenchScenarioGroundTruth:
    return ITBenchScenarioGroundTruth.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.fixture
def trial_directory() -> Path:
    """The directory of the default trial, which the command reads when no trial is selected."""
    directory = workspace.runs.trial(ITBenchRun().trial()).directory
    directory.mkdir(parents=True)
    return directory


def test_writes_one_ground_truth_file_into_the_trial_directory(trial_directory: Path) -> None:
    _export_scaled_checkout(trial_directory)

    result = CliRunner().invoke(generate_ground_truth_command, [])

    assert result.exit_code == 0
    assert "Generated ground truth for 1 injection(s)" in result.output
    ground_truth = _load(trial_directory / "ground-truth.yaml")
    assert ground_truth.source.snapshot == SNAPSHOT
    [injection] = ground_truth.injections
    [checkout] = injection.entities.faulted.kubernetes
    assert [change.path for change in checkout.changes] == ["$.spec.replicas"]
    assert [solution.id for solution in injection.solutions] == ["restore"]


def test_reads_the_trial_that_the_options_select() -> None:
    run_id = uuid.uuid4()
    directory = workspace.runs.trial(ITBenchRun(run_id, 63).trial(2)).directory
    directory.mkdir(parents=True)
    _export_scaled_checkout(directory)

    result = CliRunner().invoke(
        generate_ground_truth_command, ["--run", str(run_id), "--scenario", "63", "--trial", "2"]
    )

    assert result.exit_code == 0
    assert (directory / "ground-truth.yaml").is_file()


def test_records_option_is_gone(trial_directory: Path, tmp_path: Path) -> None:
    result = CliRunner().invoke(generate_ground_truth_command, ["--records", str(tmp_path)])

    assert result.exit_code == 2
    assert "No such option" in result.output


def test_the_buffer_option_is_gone(trial_directory: Path) -> None:
    _export_scaled_checkout(trial_directory)

    result = CliRunner().invoke(generate_ground_truth_command, ["--buffer", "30"])

    assert result.exit_code == 2
    assert "No such option" in result.output


def test_output_and_format_options(trial_directory: Path, tmp_path: Path) -> None:
    _export_scaled_checkout(trial_directory)
    target = tmp_path / "out" / "ground-truth.json"

    result = CliRunner().invoke(generate_ground_truth_command, ["--output", str(target), "--format", "json"])

    assert result.exit_code == 0
    assert json.loads(target.read_text(encoding="utf-8"))["injections"][0]["fault"]["id"] == FAULT_ID
    assert not (trial_directory / "ground-truth.yaml").exists()


def test_reports_injections_that_did_not_complete(trial_directory: Path) -> None:
    _export_scaled_checkout(trial_directory, end=False)

    result = CliRunner().invoke(generate_ground_truth_command, [])

    assert result.exit_code == 0
    assert "1 injection(s) did not complete" in result.output
    [injection] = _load(trial_directory / "ground-truth.yaml").injections
    assert injection.finished is False


def test_fails_when_there_are_no_records(trial_directory: Path) -> None:
    result = CliRunner().invoke(generate_ground_truth_command, [])

    assert result.exit_code == 1
    assert "No injection records found" in result.output
    assert not (trial_directory / "ground-truth.yaml").exists()


def test_fails_when_the_trial_does_not_exist() -> None:
    result = CliRunner().invoke(generate_ground_truth_command, ["--trial", "4"])

    assert result.exit_code == 1
    assert "does not exist" in result.output


def test_secret_values_are_never_written(trial_directory: Path) -> None:
    secret = {
        "apiVersion": "v1",
        "data": {"PASSWORD": "hunter2"},  # pragma: allowlist secret
        "kind": "Secret",
        "metadata": {"name": "credentials", "namespace": "otel-demo"},
    }
    _write_injection(
        trial_directory,
        {
            "action": {"completed": "2026-12-09T15:36:20Z", "type": "deleted"},
            "object": {"apiVersion": "v1", "kind": "Secret", "name": "credentials", "namespace": "otel-demo"},
            "root_cause": True,
        },
        fault_id="deleted-kubernetes-service",
    )
    _write_topology(trial_directory, [(BEFORE, "ADDED", secret), (AFTER, "DELETED", secret)])

    result = CliRunner().invoke(generate_ground_truth_command, [])

    assert result.exit_code == 0
    written = (trial_directory / "ground-truth.yaml").read_text(encoding="utf-8")
    assert "hunter2" not in written
    assert "<redacted>" in written
