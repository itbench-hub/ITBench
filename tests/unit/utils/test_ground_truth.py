"""Tests for deriving the ground truth of a run from exported injection records and topology rows."""

import csv
import gzip
import json

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from itbench.models.ground_truth import (
    GroundTruthChangeOperation,
    GroundTruthObjectAction,
    GroundTruthSolutionAction,
    GroundTruthSolutionRating,
)
from itbench.utils.ground_truth import (
    RECORDS_DIRECTORY,
    SNAPSHOTS_DIRECTORY,
    TOPOLOGY_FILE,
    GroundTruthError,
    derive_ground_truth,
    diff_objects,
    parse_timestamp,
    read_topology,
)

SNAPSHOT = "2026-12-09T15-46-17.000000"
BUFFER = timedelta(seconds=30)

# The record of the fixtures was created at 15:36:18Z and last updated at 15:36:21Z, so with BUFFER the window ends
# at 15:36:51. Row times are written the way the recorder writes them: Go's %v form of a time.Time.
BEFORE = "2026-12-09 15:15:47.53 +0000 UTC"
AFTER = "2026-12-09 15:36:21.2 +0000 UTC"

_COLUMNS = [
    "Timestamp",
    "TraceId",
    "SpanId",
    "TraceFlags",
    "SeverityText",
    "SeverityNumber",
    "ServiceName",
    "Body",
    "ResourceSchemaUrl",
    "ResourceAttributes",
    "ScopeSchemaUrl",
    "ScopeName",
    "ScopeVersion",
    "ScopeAttributes",
    "LogAttributes",
    "EventName",
]

DIGEST_A = "a" * 128
DIGEST_B = "b" * 128


def write_record(
    root: Path,
    fault_id: str,
    *,
    group: int = 0,
    index: int = 0,
    objects: list[dict[str, Any]] | None = None,
    targets: list[dict[str, Any]] | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Write an injection record. Without ``objects`` it is an injection that did not finish."""
    record: dict[str, Any] = {
        "createdAt": "2026-12-09T15:36:18Z",
        "fault": {"group": group, "id": fault_id, "index": index},
        "targets": targets or [],
    }
    if objects is not None:
        record["objects"] = objects
        record["updatedAt"] = ["2026-12-09T15:36:21Z"]
    record.update(extra or {})
    directory = root / RECORDS_DIRECTORY
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"injection-{group}-{index}-{fault_id}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")


def write_topology(root: Path, rows: list[tuple[str, str, dict[str, Any]]], snapshot: str = SNAPSHOT) -> None:
    """Write a topology snapshot. Each row is a time, a type (ADDED, MODIFIED or DELETED) and an object."""
    directory = root / SNAPSHOTS_DIRECTORY / snapshot
    directory.mkdir(parents=True, exist_ok=True)
    with gzip.open(directory / TOPOLOGY_FILE, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=_COLUMNS, delimiter="\t", restval="")
        writer.writeheader()
        for time, row_type, obj in rows:
            writer.writerow({"Timestamp": time, "Body": json.dumps({"object": obj, "type": row_type})})


def ref(
    kind: str,
    name: str,
    *,
    namespace: str | None = "otel-demo",
    api_version: str = "apps/v1",
    action: str | None = None,
) -> dict[str, Any]:
    """A reference to an object, as the record lists it. With ``action`` it is an entry of ``objects``."""
    item: dict[str, Any] = {"apiVersion": api_version, "kind": kind, "name": name}
    if namespace:
        item["namespace"] = namespace
    if action:
        item["action"] = action
    return item


def workload(
    name: str,
    *,
    generation: int = 1,
    replicas: int = 1,
    ready: int = 1,
    status_replicas: int | None = None,
    image: str = "app:1",
    revision: str = "1",
    version: str = "100",
    transition: str = "2026-12-09T15:15:47Z",
) -> dict[str, Any]:
    """A Deployment as the collector records it, with the fields that change on every rollout."""
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {
            "annotations": {"deployment.kubernetes.io/revision": revision},
            "generation": generation,
            "managedFields": [{"manager": f"manager-{version}"}],
            "name": name,
            "namespace": "otel-demo",
            "resourceVersion": version,
        },
        "spec": {
            "replicas": replicas,
            "template": {"spec": {"containers": [{"image": image, "name": name}]}},
        },
        "status": {
            "conditions": [
                {
                    "lastTransitionTime": transition,
                    "lastUpdateTime": transition,
                    "status": "True",
                    "type": "Available",
                }
            ],
            "observedGeneration": generation,
            "readyReplicas": ready,
            "replicas": replicas if status_replicas is None else status_replicas,
        },
    }


def config_map(name: str, data: dict[str, str], namespace: str = "otel-demo") -> dict[str, Any]:
    return {"apiVersion": "v1", "data": data, "kind": "ConfigMap", "metadata": {"name": name, "namespace": namespace}}


def secret(name: str, data: dict[str, str]) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "data": data,
        "kind": "Secret",
        "metadata": {"name": name, "namespace": "otel-demo"},
        "type": "Opaque",
    }


def pod(name: str, *, namespace: str = "otel-demo", owned: bool = False) -> dict[str, Any]:
    metadata: dict[str, Any] = {"name": name, "namespace": namespace}
    if owned:
        metadata["ownerReferences"] = [{"kind": "ReplicaSet", "name": f"{name}-rs"}]
    return {"apiVersion": "v1", "kind": "Pod", "metadata": metadata}


def scale_checkout_to_zero(root: Path) -> None:
    write_record(
        root,
        "scaled-to-zero-kubernetes-workload",
        objects=[ref("Deployment", "checkout", action="modified")],
        targets=[ref("Deployment", "checkout")],
    )
    write_topology(
        root,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", generation=2, replicas=0, ready=0, revision="2", version="200")),
        ],
    )


def test_scaled_workload_has_a_diff_and_a_restore(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)

    ground_truth = derive_ground_truth(tmp_path, BUFFER)

    [injection] = ground_truth.injections
    assert injection.finished is True
    assert injection.started_at == datetime(2026, 12, 9, 15, 36, 18, tzinfo=UTC)
    assert injection.ended_at == datetime(2026, 12, 9, 15, 36, 21, tzinfo=UTC)
    [checkout] = injection.entities.faulted.kubernetes
    assert checkout.action == GroundTruthObjectAction.Modified
    # generation, resourceVersion, managedFields, the revision annotation, observedGeneration and condition
    # times differ between the two rows and must not appear.
    assert [(c.path, c.operation, c.before, c.after) for c in checkout.changes] == [
        ("spec.replicas", GroundTruthChangeOperation.Changed, 1, 0),
        ("status.readyReplicas", GroundTruthChangeOperation.Changed, 1, 0),
        ("status.replicas", GroundTruthChangeOperation.Changed, 1, 0),
    ]
    [solution] = checkout.solutions
    assert solution.action == GroundTruthSolutionAction.Restore
    assert solution.rating == GroundTruthSolutionRating.Preferred
    assert [(f.path, f.value) for f in solution.fields] == [("spec.replicas", 1)]
    assert solution.unset == []


def test_rolled_out_image_restores_the_image_and_not_the_status(tmp_path: Path) -> None:
    """The shape of scenario 23: the image changes, then the rollout surges `status.replicas` to 2."""
    write_record(
        tmp_path,
        "unsupported-architecture-kubernetes-workload-container-image",
        objects=[ref("Deployment", "checkout", action="modified")],
        targets=[ref("Deployment", "checkout")],
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout", image="demo:3.1.0-checkout")),
            (
                "2026-12-09 15:36:21.0134704 +0000 UTC",
                "MODIFIED",
                workload("checkout", generation=2, image="hello-bench-arm64:2.0.0", revision="2", version="200"),
            ),
            (
                "2026-12-09 15:36:21.050662461 +0000 UTC",
                "MODIFIED",
                workload(
                    "checkout",
                    generation=2,
                    image="hello-bench-arm64:2.0.0",
                    revision="2",
                    status_replicas=2,
                    version="201",
                ),
            ),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert [(c.path, c.before, c.after) for c in checkout.changes] == [
        ("spec.template.spec.containers[0].image", "demo:3.1.0-checkout", "hello-bench-arm64:2.0.0"),
        ("status.replicas", 1, 2),
    ]
    [solution] = checkout.solutions
    assert [(f.path, f.value) for f in solution.fields] == [
        ("spec.template.spec.containers[0].image", "demo:3.1.0-checkout")
    ]


def test_created_quota_is_corrected_first_and_deleting_it_is_not_preferred(tmp_path: Path) -> None:
    write_record(
        tmp_path,
        "insufficient-kubernetes-resource-quota",
        objects=[
            ref("ResourceQuota", "quota", api_version="v1", action="created"),
            ref("Deployment", "checkout", action="modified"),
        ],
        targets=[ref("Deployment", "checkout")],
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", ready=0)),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    quota, checkout = injection.entities.faulted.kubernetes
    assert quota.action == GroundTruthObjectAction.Created
    assert quota.changes == []
    assert [(s.action, s.rating) for s in quota.solutions] == [
        (GroundTruthSolutionAction.Update, GroundTruthSolutionRating.Preferred),
        (GroundTruthSolutionAction.Delete, GroundTruthSolutionRating.Nonpreferred),
    ]
    # A modified target whose only difference is status has nothing to restore.
    assert [c.path for c in checkout.changes] == ["status.readyReplicas"]
    assert checkout.solutions == []


def test_created_dev_tool_is_deleted_first(tmp_path: Path) -> None:
    write_record(
        tmp_path,
        "priority-kubernetes-workload-priority-preemption",
        objects=[
            ref(
                "PriorityClass",
                "application-critical",
                namespace=None,
                api_version="scheduling.k8s.io/v1",
                action="created",
            ),
            ref("Deployment", "critical-data-collector", action="created"),
        ],
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    priority_class, collector = injection.entities.faulted.kubernetes
    # The PriorityClasses are not in the table of dev tools, so they get the general rule.
    assert [(s.action, s.rating) for s in priority_class.solutions] == [
        (GroundTruthSolutionAction.Update, GroundTruthSolutionRating.Preferred),
        (GroundTruthSolutionAction.Delete, GroundTruthSolutionRating.Nonpreferred),
    ]
    assert [(s.action, s.rating) for s in collector.solutions] == [
        (GroundTruthSolutionAction.Delete, GroundTruthSolutionRating.Preferred),
    ]


def test_valkey_fix_is_static_data_on_the_target_and_the_job_has_none(tmp_path: Path) -> None:
    write_record(
        tmp_path,
        "valkey-workload-out-of-memory",
        objects=[ref("Job", "valkey-init", api_version="batch/v1", action="created")],
        targets=[ref("Service", "valkey-cart", api_version="v1")],
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    job, service = injection.entities.faulted.kubernetes
    assert (job.kind, job.name, job.solutions) == ("Job", "valkey-init", [])
    assert (service.kind, service.name, service.action) == ("Service", "valkey-cart", GroundTruthObjectAction.Modified)
    assert [s.rating for s in service.solutions] == [GroundTruthSolutionRating.Preferred] * 2


def test_deleted_service_is_recreated_from_its_last_recorded_state(tmp_path: Path) -> None:
    service = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {
            "creationTimestamp": "2026-12-09T15:10:41Z",
            "name": "frontend",
            "namespace": "otel-demo",
            "resourceVersion": "100",
            "uid": "5a3c",
        },
        "spec": {"ports": [{"port": 8080}], "selector": {"app": "frontend"}},
        "status": {"loadBalancer": {}},
    }
    write_record(
        tmp_path,
        "deleted-kubernetes-service",
        objects=[ref("Service", "frontend", api_version="v1", action="deleted")],
        targets=[ref("Service", "frontend", api_version="v1")],
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", service), ("2026-12-09 15:36:20 +0000 UTC", "DELETED", service)])

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    [frontend] = injection.entities.faulted.kubernetes
    assert frontend.action == GroundTruthObjectAction.Deleted
    assert [(c.path, c.operation) for c in frontend.changes] == [("", GroundTruthChangeOperation.Removed)]
    [solution] = frontend.solutions
    assert solution.action == GroundTruthSolutionAction.Recreate
    assert solution.manifest == {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": "frontend", "namespace": "otel-demo"},
        "spec": {"ports": [{"port": 8080}], "selector": {"app": "frontend"}},
    }


def test_deleted_secret_manifest_keeps_digests_and_hides_everything_else(tmp_path: Path) -> None:
    write_record(
        tmp_path,
        "deleted-kubernetes-service",
        objects=[ref("Secret", "credentials", api_version="v1", action="deleted")],
    )
    plaintext = secret("credentials", {"token": "hunter2", "digest": DIGEST_A})
    write_topology(tmp_path, [(BEFORE, "ADDED", plaintext), ("2026-12-09 15:36:20 +0000 UTC", "DELETED", plaintext)])

    ground_truth = derive_ground_truth(tmp_path, BUFFER)

    [credentials] = ground_truth.injections[0].entities.faulted.kubernetes
    manifest = credentials.solutions[0].manifest
    assert isinstance(manifest, dict)
    assert manifest["data"] == {"token": "<redacted>", "digest": DIGEST_A}
    assert "hunter2" not in json.dumps(ground_truth.model_dump(mode="json"))


@pytest.mark.parametrize(
    ("restored_at", "expected_paths"),
    [
        pytest.param("2026-12-09 15:36:40 +0000 UTC", [], id="restored-inside-the-window"),
        pytest.param("2026-12-09 15:45:00 +0000 UTC", ["data.PASSWORD"], id="restored-after-the-window"),
    ],
)
def test_secret_digest_that_returns_to_its_before_value_means_restored(
    tmp_path: Path, restored_at: str, expected_paths: list[str]
) -> None:
    write_record(
        tmp_path,
        "corrupted-kubernetes-secret-credentials",
        objects=[ref("Secret", "valkey-credentials", api_version="v1", action="modified")],
        targets=[ref("Secret", "valkey-credentials", api_version="v1")],
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", secret("valkey-credentials", {"PASSWORD": DIGEST_A})),
            ("2026-12-09 15:36:20 +0000 UTC", "MODIFIED", secret("valkey-credentials", {"PASSWORD": DIGEST_B})),
            (restored_at, "MODIFIED", secret("valkey-credentials", {"PASSWORD": DIGEST_A})),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    [credentials] = injection.entities.faulted.kubernetes
    assert [c.path for c in credentials.changes] == expected_paths
    if expected_paths:
        [change] = credentials.changes
        assert (change.before, change.after) == (DIGEST_A, DIGEST_B)
        [solution] = credentials.solutions
        assert [(f.path, f.value) for f in solution.fields] == [("data.PASSWORD", DIGEST_A)]
        assert "digests" in solution.description
    else:
        assert credentials.solutions == []


def test_secret_values_that_are_not_digests_are_redacted_when_read(tmp_path: Path) -> None:
    plaintext = secret("credentials", {"token": "hunter2", "digest": DIGEST_A})
    plaintext["stringData"] = {"password": "hunter2"}  # pragma: allowlist secret
    write_topology(tmp_path, [(BEFORE, "ADDED", plaintext)])

    topology = read_topology(tmp_path)

    [row] = topology.rows[("Secret", "otel-demo", "credentials")]
    assert row.object["data"] == {"token": "<redacted>", "digest": DIGEST_A}
    assert row.object["stringData"] == {"password": "<redacted>"}


def test_cluster_scoped_node_is_matched_by_kind_and_name(tmp_path: Path) -> None:
    node = {"apiVersion": "v1", "kind": "Node", "metadata": {"name": "worker-1", "resourceVersion": "1"}, "spec": {}}
    cordoned = {**node, "spec": {"unschedulable": True}, "metadata": {"name": "worker-1", "resourceVersion": "2"}}
    # This fault id is not in the catalog, so the signals are empty.
    write_record(
        tmp_path,
        "node-fault-not-in-the-catalog",
        objects=[ref("Node", "worker-1", namespace=None, api_version="v1", action="modified")],
        targets=[ref("Node", "worker-1", namespace=None, api_version="v1")],
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", node), (AFTER, "MODIFIED", cordoned)])

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    [worker] = injection.entities.faulted.kubernetes
    assert worker.namespace is None
    assert [(c.path, c.operation, c.after) for c in worker.changes] == [
        ("spec.unschedulable", GroundTruthChangeOperation.Added, True)
    ]
    [solution] = worker.solutions
    assert (solution.fields, solution.unset) == ([], ["spec.unschedulable"])
    assert injection.entities.unchanged.kubernetes == []
    assert injection.signals.prometheus.alerts == []


def test_unfinished_record_is_reported_and_does_not_fail_the_run(tmp_path: Path) -> None:
    write_record(tmp_path, "scaled-to-zero-kubernetes-workload")
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    assert injection.finished is False
    assert injection.ended_at is None
    assert injection.started_at == datetime(2026, 12, 9, 15, 36, 18, tzinfo=UTC)
    assert injection.entities.faulted.kubernetes == []
    assert injection.entities.unchanged.kubernetes == []


def test_faulted_object_missing_from_the_topology_has_no_changes_or_solutions(tmp_path: Path) -> None:
    write_record(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        objects=[ref("Deployment", "ghost", action="modified")],
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    [ghost] = injection.entities.faulted.kubernetes
    assert (ghost.changes, ghost.solutions) == ([], [])


def test_only_the_last_snapshot_is_read(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)
    # An earlier snapshot is a subset of the last one. It must not be read, whatever it holds.
    write_topology(
        tmp_path,
        [(BEFORE, "ADDED", workload("checkout", replicas=5))],
        snapshot="2026-12-09T15-31-17.000000",
    )

    ground_truth = derive_ground_truth(tmp_path, BUFFER)

    assert ground_truth.source.snapshot == SNAPSHOT
    assert ground_truth.source.newest_row_at == datetime(2026, 12, 9, 15, 36, 21, 200000, tzinfo=UTC)
    [checkout] = ground_truth.injections[0].entities.faulted.kubernetes
    assert checkout.changes[0].before == 1


@pytest.mark.parametrize(
    ("row_time", "has_changes"),
    [
        pytest.param("2026-12-09 15:36:51 +0000 UTC", True, id="at-the-end-of-the-window"),
        pytest.param("2026-12-09 15:36:51.001 +0000 UTC", False, id="a-millisecond-after-the-window"),
    ],
)
def test_the_window_ends_at_the_last_update_plus_the_buffer(tmp_path: Path, row_time: str, has_changes: bool) -> None:
    write_record(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        objects=[ref("Deployment", "checkout", action="modified")],
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (row_time, "MODIFIED", workload("checkout", replicas=0)),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert bool(checkout.changes) is has_changes


def test_a_zero_buffer_ends_the_window_at_the_last_update(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)

    [injection] = derive_ground_truth(tmp_path, timedelta(0)).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert checkout.changes == []


def test_unnamed_objects_are_unchanged_or_report_what_changed(tmp_path: Path) -> None:
    write_record(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        objects=[ref("Deployment", "checkout", action="modified")],
        targets=[ref("Deployment", "checkout")],
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", replicas=0, ready=0)),
            # Only its status changes, which is not reported for an object the record does not name.
            (BEFORE, "ADDED", workload("cart")),
            ("2026-12-09 15:36:25 +0000 UTC", "MODIFIED", workload("cart", ready=0)),
            (BEFORE, "ADDED", config_map("settings", {"mode": "a"})),
            ("2026-12-09 15:36:30 +0000 UTC", "MODIFIED", config_map("settings", {"mode": "b"})),
            (BEFORE, "ADDED", config_map("old", {})),
            ("2026-12-09 15:36:30 +0000 UTC", "DELETED", config_map("old", {})),
            (BEFORE, "ADDED", config_map("unchanged", {"mode": "a"})),
            (BEFORE, "ADDED", config_map("elsewhere", {}, namespace="kube-system")),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    observed = {
        obj.name: [(c.path, c.operation, c.before, c.after) for c in obj.changes]
        for obj in injection.entities.unchanged.kubernetes
    }
    assert observed == {
        "cart": [],
        "old": [("", GroundTruthChangeOperation.Removed, None, None)],
        "settings": [("data.mode", GroundTruthChangeOperation.Changed, "a", "b")],
        "unchanged": [],
    }


def test_objects_created_in_the_window_with_no_owner_are_deployed(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)
    event = {"apiVersion": "v1", "kind": "Event", "metadata": {"name": "checkout.1", "namespace": "otel-demo"}}
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", generation=2, replicas=0, ready=0)),
            ("2026-12-09 15:36:30 +0000 UTC", "ADDED", pod("debug")),
            ("2026-12-09 15:40:00 +0000 UTC", "ADDED", pod("late")),
            ("2026-12-09 15:36:30 +0000 UTC", "ADDED", pod("owned", owned=True)),
            ("2026-12-09 15:36:30 +0000 UTC", "ADDED", pod("elsewhere", namespace="kube-system")),
            ("2026-12-09 15:36:30 +0000 UTC", "ADDED", event),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, BUFFER).injections

    assert [(o.kind, o.name, o.namespace, o.api_version) for o in injection.entities.deployed.kubernetes] == [
        ("Pod", "debug", "otel-demo", "v1")
    ]
    assert injection.entities.unchanged.kubernetes == []


def test_several_injections_are_ordered_and_do_not_report_each_others_objects(tmp_path: Path) -> None:
    # Written out of order on purpose.
    write_record(tmp_path, "deleted-kubernetes-service", group=1)
    write_record(
        tmp_path,
        "corrupted-kubernetes-secret-credentials",
        index=1,
        objects=[ref("Secret", "valkey-credentials", api_version="v1", action="modified")],
        targets=[ref("Secret", "valkey-credentials", api_version="v1")],
    )
    write_record(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        objects=[ref("Deployment", "checkout", action="modified")],
        targets=[ref("Deployment", "checkout")],
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", replicas=0, ready=0)),
            (BEFORE, "ADDED", secret("valkey-credentials", {"PASSWORD": DIGEST_A})),
            (AFTER, "MODIFIED", secret("valkey-credentials", {"PASSWORD": DIGEST_B})),
            (BEFORE, "ADDED", config_map("settings", {"mode": "a"})),
        ],
    )

    ground_truth = derive_ground_truth(tmp_path, BUFFER)

    assert [(i.fault.group, i.fault.index, i.finished) for i in ground_truth.injections] == [
        (0, 0, True),
        (0, 1, True),
        (1, 0, False),
    ]
    for injection in ground_truth.injections[:2]:
        assert [o.name for o in injection.entities.unchanged.kubernetes] == ["settings"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "2026-12-09 15:15:47.49717891 +0000 UTC",
            datetime(2026, 12, 9, 15, 15, 47, 497178, tzinfo=UTC),
            id="go-eight-digits",
        ),
        pytest.param(
            "2026-12-09 15:45:59.488993427 +0000 UTC",
            datetime(2026, 12, 9, 15, 45, 59, 488993, tzinfo=UTC),
            id="go-nine-digits",
        ),
        pytest.param(
            "2026-12-09 15:36:21 +0000 UTC",
            datetime(2026, 12, 9, 15, 36, 21, tzinfo=UTC),
            id="go-whole-second",
        ),
        pytest.param("2026-12-09 15:36:21.01347", datetime(2026, 12, 9, 15, 36, 21, 13470, tzinfo=UTC), id="no-suffix"),
        pytest.param("2026-12-09T15:36:21Z", datetime(2026, 12, 9, 15, 36, 21, tzinfo=UTC), id="iso-z"),
        pytest.param("2026-12-09T15:36:21+02:00", datetime(2026, 12, 9, 13, 36, 21, tzinfo=UTC), id="iso-offset"),
    ],
)
def test_parse_timestamp(text: str, expected: datetime) -> None:
    assert parse_timestamp(text) == expected


def test_parse_timestamp_rejects_other_text() -> None:
    with pytest.raises(GroundTruthError, match="Unrecognised timestamp"):
        parse_timestamp("yesterday")


def test_diff_quotes_keys_that_contain_dots() -> None:
    changes = diff_objects(
        {"metadata": {"annotations": {}}},
        {"metadata": {"annotations": {"example.com/owner": "team"}}},
    )

    assert [(c.path, c.operation) for c in changes] == [
        ('metadata.annotations["example.com/owner"]', GroundTruthChangeOperation.Added)
    ]


def test_diff_reports_lists_of_different_length_as_one_change() -> None:
    changes = diff_objects({"spec": {"ports": [{"port": 1}]}}, {"spec": {"ports": [{"port": 1}, {"port": 2}]}})

    assert [(c.path, c.before, c.after) for c in changes] == [("spec.ports", [{"port": 1}], [{"port": 1}, {"port": 2}])]


def test_no_records_fails(tmp_path: Path) -> None:
    with pytest.raises(GroundTruthError, match="No injection records found"):
        derive_ground_truth(tmp_path, BUFFER)


def test_a_record_with_an_unknown_key_fails(tmp_path: Path) -> None:
    write_record(tmp_path, "scaled-to-zero-kubernetes-workload", objects=[], extra={"surprise": 1})

    with pytest.raises(GroundTruthError, match="Invalid injection record"):
        derive_ground_truth(tmp_path, BUFFER)


def test_no_snapshot_fails(tmp_path: Path) -> None:
    write_record(tmp_path, "scaled-to-zero-kubernetes-workload")

    with pytest.raises(GroundTruthError, match="No topology snapshot found"):
        derive_ground_truth(tmp_path, BUFFER)


def test_last_snapshot_without_the_topology_file_fails(tmp_path: Path) -> None:
    write_record(tmp_path, "scaled-to-zero-kubernetes-workload")
    (tmp_path / SNAPSHOTS_DIRECTORY / SNAPSHOT).mkdir(parents=True)

    with pytest.raises(GroundTruthError, match="has no k8s_topology_objects"):
        derive_ground_truth(tmp_path, BUFFER)


def test_unreadable_row_fails_with_its_line_number(tmp_path: Path) -> None:
    directory = tmp_path / SNAPSHOTS_DIRECTORY / SNAPSHOT
    directory.mkdir(parents=True)
    with gzip.open(directory / TOPOLOGY_FILE, "wt", encoding="utf-8") as handle:
        handle.write("Timestamp\tBody\n2026-12-09 15:15:47 +0000 UTC\tnot json\n")

    with pytest.raises(GroundTruthError, match="Unreadable topology row 2"):
        read_topology(tmp_path)
