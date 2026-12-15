"""Tests for the injection record models, one per file the Ansible roles write."""

import pytest

from pydantic import ValidationError

from itbench.models.ground_truth import GroundTruthObjectAction
from itbench.models.injection_record import (
    InjectionRecordEntry,
    InjectionRecordMetadata,
    InjectionRecordStatus,
    InjectionRecordStatusType,
    InjectionRecordSummary,
    InjectionRecordWaiterPhase,
    WaiterRecordMetadata,
)

_ENTRY = """
{
  "action": {"completed": "2026-12-09T15:36:20.123456Z", "type": "modified", "paths": ["$.spec.replicas"]},
  "object": {"apiVersion": "apps/v1", "kind": "Deployment", "name": "checkout", "namespace": "otel-demo"},
  "root_cause": true
}
"""


def test_status_file() -> None:
    status = InjectionRecordStatus.model_validate_json('{"status": "failed", "timestamp": "2026-12-09T15:36:21.5Z"}')

    assert status.status == InjectionRecordStatusType.Failed
    assert status.timestamp.utcoffset().total_seconds() == 0  # type: ignore[union-attr]
    assert status.timestamp.microsecond == 500000


def test_status_file_rejects_an_unknown_status() -> None:
    with pytest.raises(ValidationError):
        InjectionRecordStatus.model_validate_json('{"status": "paused", "timestamp": "2026-12-09T15:36:21Z"}')


def test_entry_file() -> None:
    entry = InjectionRecordEntry.model_validate_json(_ENTRY)

    assert entry.action.type == GroundTruthObjectAction.Modified
    assert entry.action.paths == ["$.spec.replicas"]
    assert entry.action.completed.microsecond == 123456
    assert (entry.object.api_version, entry.object.kind, entry.object.name, entry.object.namespace) == (
        "apps/v1",
        "Deployment",
        "checkout",
        "otel-demo",
    )
    assert entry.root_cause is True


def test_entry_of_a_cluster_scoped_object_has_no_namespace_and_no_paths() -> None:
    entry = InjectionRecordEntry.model_validate_json(
        '{"action": {"completed": "2026-12-09T15:36:20Z", "type": "created"},'
        ' "object": {"apiVersion": "scheduling.k8s.io/v1", "kind": "PriorityClass", "name": "critical"},'
        ' "root_cause": false}'
    )

    assert entry.object.namespace is None
    assert entry.action.paths == []
    assert entry.root_cause is False


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(_ENTRY.replace('"root_cause": true', '"root_cause": true, "value": 0'), id="unknown-key"),
        pytest.param(_ENTRY.replace('"type": "modified"', '"type": "patched"'), id="unknown-action-type"),
        pytest.param(_ENTRY.replace(',\n  "root_cause": true', ""), id="missing-root-cause"),
    ],
)
def test_entry_file_is_strict(content: str) -> None:
    with pytest.raises(ValidationError):
        InjectionRecordEntry.model_validate_json(content)


def test_injection_metadata_file() -> None:
    metadata = InjectionRecordMetadata.model_validate_json(
        '{"fault": {"group": 1, "id": "scaled-to-zero-kubernetes-workload", "index": 2},'
        ' "targets": [{"kubernetes": {"apiVersion": "apps/v1", "kind": "Deployment", "name": "checkout",'
        ' "namespace": "otel-demo"}}]}'
    )

    assert metadata.fault.model_dump() == {"group": 1, "id": "scaled-to-zero-kubernetes-workload", "index": 2}
    assert [target.kubernetes.name for target in metadata.targets] == ["checkout"]


def test_injection_metadata_targets_default_to_empty() -> None:
    metadata = InjectionRecordMetadata.model_validate_json('{"fault": {"group": 0, "id": "x", "index": 0}}')

    assert metadata.targets == []


def test_waiter_metadata_file() -> None:
    metadata = WaiterRecordMetadata.model_validate_json(
        '{"waiter": {"id": "pause-execution", "index": 0, "phase": "pre-injection"}}'
    )

    assert metadata.waiter.phase == InjectionRecordWaiterPhase.PreInjection


def test_waiter_metadata_rejects_an_unknown_phase() -> None:
    with pytest.raises(ValidationError):
        WaiterRecordMetadata.model_validate_json('{"waiter": {"id": "pause-execution", "index": 0, "phase": "during"}}')


def test_summary_file() -> None:
    summary = InjectionRecordSummary.model_validate_json(
        '{"started": "2026-12-09T15:36:00.000000Z", "ended": "2026-12-09T15:37:00.000000Z"}'
    )

    assert (summary.ended - summary.started).total_seconds() == 60


def test_summary_file_ignores_the_keys_of_the_role() -> None:
    faults = InjectionRecordSummary.model_validate_json(
        '{"started": "2026-12-09T15:36:00Z", "ended": "2026-12-09T15:37:00Z",'
        ' "injections": {"count": 1, "random": {"seed": 7}}}'
    )
    waiters = InjectionRecordSummary.model_validate_json(
        '{"started": "2026-12-09T15:36:00Z", "ended": "2026-12-09T15:37:00Z", "waiters": 2}'
    )

    assert faults.ended == waiters.ended


def test_summary_file_requires_both_times() -> None:
    with pytest.raises(ValidationError):
        InjectionRecordSummary.model_validate_json('{"started": "2026-12-09T15:36:00Z"}')
