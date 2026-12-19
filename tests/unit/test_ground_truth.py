"""Tests for deriving the ground truth of a run from injection record directories and topology rows."""

import csv
import gzip
import json

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from itbench.ground_truth import (
    RECORDS_DIRECTORY,
    TOPOLOGY_FILE,
    ITBenchGroundTruthGenerator,
    ITBenchGroundTruthGeneratorError,
)
from itbench.library.fault import fault_library
from itbench.models.entries.targets import ITBenchLibraryTargetsEntry
from itbench.models.kubernetes import KUBERNETES_KIND_CLASSES
from itbench.models.records.ground_truth import (
    ChangeOperation,
    ITBenchScenarioGroundTruth,
    ObjectAction,
    SolutionAction,
    SolutionRating,
    SolutionStrategy,
)

# Every injection of the fixtures starts at 15:36:18, ends at 15:36:21 and writes its entries at 15:36:20.5. The group
# ends at 15:36:40, when its latest summary ended. Row times are written the way the recorder writes them: Go's %v
# form of a time.Time.
STARTED = "2026-12-09T15:36:18.000000Z"
ENDED = "2026-12-09T15:36:21.000000Z"
COMPLETED = "2026-12-09T15:36:20.500000Z"
GROUP_ENDED = "2026-12-09T15:36:40.000000Z"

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

REPLICAS = "$.spec.replicas"
CHECKOUT_IMAGE = "$.spec.template.spec.containers[?(@.name=='checkout')].image"


def derive_ground_truth(
    root: Path, catalog: dict[str, ITBenchLibraryTargetsEntry] | None = None
) -> ITBenchScenarioGroundTruth:
    """Derive the ground truth of the trial in *root*, with the faults of the real library and a targets *catalog*."""
    return ITBenchGroundTruthGenerator(root, fault_library, catalog).scenario()


def otel_demo_catalog() -> dict[str, ITBenchLibraryTargetsEntry]:
    """The targets of an application that has a Deployment and a Service for checkout, and a Deployment for cart."""
    entry = ITBenchLibraryTargetsEntry.model_validate(
        {
            "application": "opentelemetry-demo",
            "native": {"kubernetes": {"deployments": ["cart", "checkout"], "services": ["checkout"]}},
        }
    )
    return {entry.id: entry}


def resolved_target(kind: str, name: str, namespace: str = "otel-demo") -> dict[str, Any]:
    """A target the way ``ITBenchScenarioLibrary.resolve_target`` hands it to Ansible, which writes it to the record."""
    return KUBERNETES_KIND_CLASSES[kind](kind=kind, name=name, namespace=namespace).model_dump(
        mode="json", by_alias=True, exclude_none=True
    )


def service(name: str, *, namespace: str = "otel-demo") -> dict[str, Any]:
    return {"apiVersion": "v1", "kind": "Service", "metadata": {"name": name, "namespace": namespace}}


def write_json(path: Path, content: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding="utf-8")


def write_group(root: Path, group: int = 0, *, ended: str = GROUP_ENDED, phase: str | None = None) -> None:
    """Write the ``summary.json`` of the injections of a group, or of its ``pre-injection`` or ``post-injection`` phase."""
    directory = root / f"{group}-fault" / phase if phase else root / f"{group}-fault"
    write_json(directory / "summary.json", {"started": STARTED, "ended": ended})


def ref(kind: str, name: str, *, namespace: str | None = "otel-demo", api_version: str = "apps/v1") -> dict[str, Any]:
    """A reference to an object, as the scenario and the entries write it."""
    item: dict[str, Any] = {"apiVersion": api_version, "kind": kind, "name": name}
    if namespace:
        item["namespace"] = namespace
    return item


def entry(
    action: str,
    kind: str,
    name: str,
    *,
    paths: tuple[str, ...] = (),
    root_cause: bool = True,
    namespace: str | None = "otel-demo",
    api_version: str = "apps/v1",
) -> dict[str, Any]:
    """The content of an ``<n>-entry.json`` file."""
    performed: dict[str, Any] = {"completed": COMPLETED, "type": action}
    if paths:
        performed["paths"] = list(paths)
    return {
        "action": performed,
        "object": ref(kind, name, namespace=namespace, api_version=api_version),
        "root_cause": root_cause,
    }


def write_injection(
    root: Path,
    fault_id: str,
    *,
    group: int = 0,
    index: int = 0,
    entries: tuple[dict[str, Any], ...] = (),
    targets: tuple[dict[str, Any], ...] = (),
    end: str | None = "completed",
) -> None:
    """Write ``<group>-fault/<index>-<fault id>/``. With ``end=None`` it has no end status, like a stopped playbook."""
    directory = root / f"{group}-fault" / f"{index}-{fault_id}"
    write_json(
        directory / "metadata.json",
        {
            "fault": {"group": group, "id": fault_id, "index": index},
            "targets": [{"kubernetes": target} for target in targets],
        },
    )
    write_json(directory / "0-status.json", {"status": "started", "timestamp": STARTED})
    if end:
        write_json(directory / "1-status.json", {"status": end, "timestamp": ENDED})
    for number, item in enumerate(entries, start=1):
        write_json(directory / f"{number}-entry.json", item)


def write_waiter(
    root: Path,
    waiter_id: str,
    *,
    group: int = 0,
    index: int = 0,
    phase: str = "pre-injection",
    entries: tuple[dict[str, Any], ...] = (),
) -> None:
    """Write ``<group>-fault/<phase>/<index>-<waiter id>/``."""
    directory = root / f"{group}-fault" / phase / f"{index}-{waiter_id}"
    write_json(directory / "metadata.json", {"waiter": {"id": waiter_id, "index": index, "phase": phase}})
    write_json(directory / "0-status.json", {"status": "started", "timestamp": STARTED})
    write_json(directory / "1-status.json", {"status": "completed", "timestamp": ENDED})
    for number, item in enumerate(entries, start=1):
        write_json(directory / f"{number}-entry.json", item)


def write_topology(root: Path, rows: list[tuple[str, str, dict[str, Any]]]) -> None:
    """Write the topology dump. Each row is a time, a type (ADDED, MODIFIED or DELETED) and an object."""
    directory = root / RECORDS_DIRECTORY
    directory.mkdir(parents=True, exist_ok=True)
    with gzip.open(directory / TOPOLOGY_FILE, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=_COLUMNS, delimiter="\t", restval="")
        writer.writeheader()
        for time, row_type, obj in rows:
            writer.writerow({"Timestamp": time, "Body": json.dumps({"object": obj, "type": row_type})})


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
    write_group(root)
    write_injection(
        root,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
        targets=(ref("Deployment", "checkout"),),
    )
    write_topology(
        root,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", generation=2, replicas=0, ready=0, revision="2", version="200")),
        ],
    )


def test_scaled_workload_has_injected_and_observed_changes_and_a_restore_solution(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)

    ground_truth = derive_ground_truth(tmp_path)

    [injection] = ground_truth.injections
    assert injection.finished is True
    assert injection.started == datetime(2026, 12, 9, 15, 36, 18, tzinfo=UTC)
    assert injection.ended == datetime(2026, 12, 9, 15, 36, 21, tzinfo=UTC)
    [checkout] = injection.entities.faulted.kubernetes
    assert checkout.action == ObjectAction.Modified
    assert checkout.root_cause is True
    assert checkout.paths == [REPLICAS]
    # generation, resourceVersion, managedFields, the revision annotation, observedGeneration and condition
    # times differ between the two rows and must not appear anywhere.
    assert [(c.path, c.operation, c.before, c.after) for c in checkout.changes] == [
        (REPLICAS, ChangeOperation.Changed, 1, 0),
    ]
    assert [(c.path, c.before, c.after) for c in checkout.observed_changes] == [
        ("$.status.readyReplicas", 1, 0),
        ("$.status.replicas", 1, 0),
    ]
    assert checkout.unmatched_paths == []
    [solution] = injection.solutions
    assert (solution.id, solution.strategy, solution.rating, solution.domains) == (
        "restore",
        SolutionStrategy.Restore,
        SolutionRating.Preferred,
        [],
    )
    [step] = solution.steps
    assert step.action == SolutionAction.Restore
    assert (step.object.kind, step.object.name, step.object.namespace) == ("Deployment", "checkout", "otel-demo")
    assert [(f.path, f.value) for f in step.fields] == [(REPLICAS, 1)]
    assert step.unset == []


def test_the_state_before_is_the_latest_row_at_the_start_of_the_injection(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            ("2026-12-09 15:30:00 +0000 UTC", "MODIFIED", workload("checkout", replicas=3)),
            (AFTER, "MODIFIED", workload("checkout", replicas=0)),
        ],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert [(c.before, c.after) for c in checkout.changes] == [(3, 0)]


def test_rolled_out_image_restores_the_image_by_name_and_not_the_status(tmp_path: Path) -> None:
    """The shape of scenario 23: the image changes, then the rollout surges `status.replicas` to 2."""
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "unsupported-architecture-kubernetes-workload-container-image",
        entries=(entry("modified", "Deployment", "checkout", paths=(CHECKOUT_IMAGE,)),),
        targets=(ref("Deployment", "checkout"),),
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

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert [(c.path, c.before, c.after) for c in checkout.changes] == [
        (CHECKOUT_IMAGE, "demo:3.1.0-checkout", "hello-bench-arm64:2.0.0"),
    ]
    assert [(c.path, c.before, c.after) for c in checkout.observed_changes] == [("$.status.replicas", 1, 2)]
    [solution] = injection.solutions
    assert [(f.path, f.value) for f in solution.steps[0].fields] == [(CHECKOUT_IMAGE, "demo:3.1.0-checkout")]


def test_an_entry_with_no_paths_counts_the_whole_diff_as_injected(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout"),),
    )
    write_topology(
        tmp_path,
        [(BEFORE, "ADDED", workload("checkout")), (AFTER, "MODIFIED", workload("checkout", replicas=0, ready=0))],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert [c.path for c in checkout.changes] == [REPLICAS, "$.status.readyReplicas", "$.status.replicas"]
    assert checkout.observed_changes == []
    assert checkout.unmatched_paths == []
    # Status follows from the spec, so it is not part of the restore step.
    assert [f.path for f in injection.solutions[0].steps[0].fields] == [REPLICAS]


def test_a_recorded_path_that_matches_no_change_is_listed(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=("$.spec.template.spec.nodeSelector",)),),
    )
    write_topology(
        tmp_path,
        [(BEFORE, "ADDED", workload("checkout")), (AFTER, "MODIFIED", workload("checkout", replicas=0))],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert checkout.changes == []
    assert [c.path for c in checkout.observed_changes] == [REPLICAS, "$.status.replicas"]
    assert checkout.unmatched_paths == ["$.spec.template.spec.nodeSelector"]
    assert injection.solutions == []


def test_a_parent_path_matches_the_changes_below_it(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "corrupted-kubernetes-secret-credentials",
        entries=(entry("modified", "Secret", "valkey-credentials", paths=("$.data",), api_version="v1"),),
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", secret("valkey-credentials", {"PASSWORD": DIGEST_A})),
            ("2026-12-09 15:36:20 +0000 UTC", "MODIFIED", secret("valkey-credentials", {"PASSWORD": DIGEST_B})),
        ],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [credentials] = injection.entities.faulted.kubernetes
    assert [(c.path, c.before, c.after) for c in credentials.changes] == [("$.data.PASSWORD", DIGEST_A, DIGEST_B)]
    assert credentials.unmatched_paths == []


def test_an_action_that_undoes_itself_is_listed_with_no_net_change(tmp_path: Path) -> None:
    """The shape of the quota fault: the Deployment is scaled to 0 and back, and the quota is created."""
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "insufficient-kubernetes-resource-quota",
        entries=(
            entry("created", "ResourceQuota", "otel-demo", api_version="v1"),
            entry("modified", "Deployment", "checkout", paths=(REPLICAS,), root_cause=False),
            entry("modified", "Deployment", "checkout", paths=(REPLICAS,), root_cause=False),
        ),
        targets=(ref("Deployment", "checkout"),),
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            ("2026-12-09 15:36:19 +0000 UTC", "MODIFIED", workload("checkout", replicas=0, ready=0)),
            ("2026-12-09 15:36:20 +0000 UTC", "MODIFIED", workload("checkout", generation=3, ready=0)),
        ],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    quota, checkout = injection.entities.faulted.kubernetes
    assert (quota.kind, quota.action, quota.root_cause, quota.paths) == (
        "ResourceQuota",
        ObjectAction.Created,
        True,
        [],
    )
    assert (checkout.action, checkout.root_cause, checkout.paths) == (
        ObjectAction.Modified,
        False,
        [REPLICAS],
    )
    assert checkout.changes == []
    assert checkout.unmatched_paths == [REPLICAS]
    assert [c.path for c in checkout.observed_changes] == ["$.status.readyReplicas"]
    # Only the objects that are the root cause have a step. A created object gets the vague update, not a delete.
    [solution] = injection.solutions
    [step] = solution.steps
    assert (step.action, step.object.kind, step.object.name) == (
        SolutionAction.Update,
        "ResourceQuota",
        "otel-demo",
    )


def test_an_object_that_is_not_the_root_cause_keeps_its_changes_and_has_no_solution(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,), root_cause=False),),
    )
    write_topology(
        tmp_path,
        [(BEFORE, "ADDED", workload("checkout")), (AFTER, "MODIFIED", workload("checkout", replicas=0))],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert checkout.root_cause is False
    assert [c.path for c in checkout.changes] == [REPLICAS]
    assert injection.solutions == []


def test_valkey_fix_is_static_data_on_the_first_target(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "valkey-workload-out-of-memory",
        entries=(entry("created", "Job", "valkey-init", api_version="batch/v1"),),
        targets=(ref("Service", "valkey-cart", api_version="v1"),),
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path).injections

    [job] = injection.entities.faulted.kubernetes
    assert (job.kind, job.name, job.action) == ("Job", "valkey-init", ObjectAction.Created)
    assert [(s.id, s.strategy, s.rating) for s in injection.solutions] == [
        ("restart-valkey", SolutionStrategy.Static, SolutionRating.Preferred),
        ("reset-valkey-settings", SolutionStrategy.Static, SolutionRating.Preferred),
    ]
    for solution in injection.solutions:
        [step] = solution.steps
        assert (step.object.kind, step.object.name) == ("Service", "valkey-cart")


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
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "deleted-kubernetes-service",
        entries=(entry("deleted", "Service", "frontend", api_version="v1"),),
        targets=(ref("Service", "frontend", api_version="v1"),),
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", service), ("2026-12-09 15:36:20 +0000 UTC", "DELETED", service)])

    [injection] = derive_ground_truth(tmp_path).injections

    [frontend] = injection.entities.faulted.kubernetes
    assert frontend.action == ObjectAction.Deleted
    assert [(c.path, c.operation) for c in frontend.changes] == [("$", ChangeOperation.Removed)]
    [solution] = injection.solutions
    [step] = solution.steps
    assert step.action == SolutionAction.Recreate
    assert step.manifest == {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": "frontend", "namespace": "otel-demo"},
        "spec": {"ports": [{"port": 8080}], "selector": {"app": "frontend"}},
    }


def test_deleted_secret_manifest_keeps_digests_and_hides_everything_else(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "deleted-kubernetes-service",
        entries=(entry("deleted", "Secret", "credentials", api_version="v1"),),
    )
    plaintext = secret("credentials", {"token": "hunter2", "digest": DIGEST_A})
    write_topology(tmp_path, [(BEFORE, "ADDED", plaintext), ("2026-12-09 15:36:20 +0000 UTC", "DELETED", plaintext)])

    ground_truth = derive_ground_truth(tmp_path)

    manifest = ground_truth.injections[0].solutions[0].steps[0].manifest
    assert isinstance(manifest, dict)
    assert manifest["data"] == {"token": "<redacted>", "digest": DIGEST_A}
    assert "hunter2" not in json.dumps(ground_truth.model_dump(mode="json"))


@pytest.mark.parametrize(
    ("restored_at", "expected_paths"),
    [
        pytest.param("2026-12-09 15:36:25 +0000 UTC", [], id="restored-inside-the-window"),
        pytest.param("2026-12-09 15:45:00 +0000 UTC", ["$.data.PASSWORD"], id="restored-after-the-window"),
    ],
)
def test_secret_digest_that_returns_to_its_before_value_means_restored(
    tmp_path: Path, restored_at: str, expected_paths: list[str]
) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "corrupted-kubernetes-secret-credentials",
        entries=(entry("modified", "Secret", "valkey-credentials", paths=("$.data",), api_version="v1"),),
        targets=(ref("Secret", "valkey-credentials", api_version="v1"),),
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", secret("valkey-credentials", {"PASSWORD": DIGEST_A})),
            ("2026-12-09 15:36:20 +0000 UTC", "MODIFIED", secret("valkey-credentials", {"PASSWORD": DIGEST_B})),
            (restored_at, "MODIFIED", secret("valkey-credentials", {"PASSWORD": DIGEST_A})),
        ],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [credentials] = injection.entities.faulted.kubernetes
    assert [c.path for c in credentials.changes] == expected_paths
    if expected_paths:
        [change] = credentials.changes
        assert (change.before, change.after) == (DIGEST_A, DIGEST_B)
        [step] = injection.solutions[0].steps
        assert [(f.path, f.value) for f in step.fields] == [("$.data.PASSWORD", DIGEST_A)]
        assert "digests" in step.description
    else:
        assert credentials.unmatched_paths == ["$.data"]
        assert injection.solutions == []


def test_secret_values_that_are_not_digests_are_redacted_when_read(tmp_path: Path) -> None:
    plaintext = secret("credentials", {"token": "hunter2", "digest": DIGEST_A})
    plaintext["stringData"] = {"password": "hunter2"}  # pragma: allowlist secret
    write_topology(tmp_path, [(BEFORE, "ADDED", plaintext)])

    topology = ITBenchGroundTruthGenerator(tmp_path, fault_library).topology

    [row] = topology.rows[("Secret", "otel-demo", "credentials")]
    assert row.object["data"] == {"token": "<redacted>", "digest": DIGEST_A}
    assert row.object["stringData"] == {"password": "<redacted>"}


def test_cluster_scoped_node_is_matched_by_kind_and_name(tmp_path: Path) -> None:
    node = {"apiVersion": "v1", "kind": "Node", "metadata": {"name": "worker-1", "resourceVersion": "1"}, "spec": {}}
    cordoned = {**node, "spec": {"unschedulable": True}, "metadata": {"name": "worker-1", "resourceVersion": "2"}}
    write_group(tmp_path)
    # This fault id is not in the catalog, so the signals are empty.
    write_injection(
        tmp_path,
        "node-fault-not-in-the-catalog",
        entries=(
            entry("modified", "Node", "worker-1", paths=("$.spec.unschedulable",), namespace=None, api_version="v1"),
        ),
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", node), (AFTER, "MODIFIED", cordoned)])

    [injection] = derive_ground_truth(tmp_path).injections

    [worker] = injection.entities.faulted.kubernetes
    assert worker.namespace is None
    assert [(c.path, c.operation, c.after) for c in worker.changes] == [
        ("$.spec.unschedulable", ChangeOperation.Added, True)
    ]
    [step] = injection.solutions[0].steps
    assert (step.fields, step.unset) == ([], ["$.spec.unschedulable"])
    assert injection.entities.unchanged.kubernetes == []
    assert injection.signals.prometheus.alerts == []


@pytest.mark.parametrize(
    ("end", "ended"),
    [
        pytest.param(None, None, id="no-end-status"),
        pytest.param("failed", datetime(2026, 12, 9, 15, 36, 21, tzinfo=UTC), id="failed"),
    ],
)
def test_an_injection_that_did_not_complete_is_reported_and_does_not_fail_the_run(
    tmp_path: Path, end: str | None, ended: datetime | None
) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
        end=end,
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path).injections

    assert injection.finished is False
    assert injection.ended == ended
    assert injection.started == datetime(2026, 12, 9, 15, 36, 18, tzinfo=UTC)
    assert injection.entities.faulted.kubernetes == []
    assert injection.entities.unchanged.kubernetes == []
    assert injection.solutions == []


def test_faulted_object_missing_from_the_topology_has_no_changes_or_solutions(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "ghost", paths=(REPLICAS,)),),
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path).injections

    [ghost] = injection.entities.faulted.kubernetes
    assert (ghost.changes, ghost.unmatched_paths, injection.solutions) == ([], [REPLICAS], [])


def test_the_topology_file_in_the_records_directory_is_read(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)

    ground_truth = derive_ground_truth(tmp_path)

    assert ground_truth.source.newest_row_at == datetime(2026, 12, 9, 15, 36, 21, 200000, tzinfo=UTC)
    [checkout] = ground_truth.injections[0].entities.faulted.kubernetes
    assert checkout.changes[0].before == 1


@pytest.mark.parametrize(
    ("row_time", "has_changes"),
    [
        pytest.param("2026-12-09 15:36:40 +0000 UTC", True, id="at-the-end-of-the-group"),
        pytest.param("2026-12-09 15:36:40.001 +0000 UTC", False, id="a-millisecond-after-the-group"),
    ],
)
def test_the_state_after_is_the_latest_row_at_the_end_of_the_group(
    tmp_path: Path, row_time: str, has_changes: bool
) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
    )
    write_topology(
        tmp_path,
        [(BEFORE, "ADDED", workload("checkout")), (row_time, "MODIFIED", workload("checkout", replicas=0))],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert bool(checkout.changes) is has_changes


def test_the_group_ends_when_its_latest_summary_ended(tmp_path: Path) -> None:
    write_group(tmp_path, ended="2026-12-09T15:36:30.000000Z")
    write_group(tmp_path, phase="pre-injection", ended="2026-12-09T15:36:25.000000Z")
    write_group(tmp_path, phase="post-injection", ended="2026-12-09T15:36:40.000000Z")
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
    )
    # After the summary of the injections, before the one of the post-injection waiters.
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            ("2026-12-09 15:36:35 +0000 UTC", "MODIFIED", workload("checkout", replicas=0)),
        ],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert checkout.changes


def test_a_group_without_the_faults_summary_ends_at_the_summaries_that_exist(tmp_path: Path) -> None:
    # A failed pre-injection waiter stops the group before the faults role writes its summary.
    write_group(tmp_path, phase="pre-injection")
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
    )
    write_topology(
        tmp_path,
        [(BEFORE, "ADDED", workload("checkout")), (AFTER, "MODIFIED", workload("checkout", replicas=0))],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    [checkout] = injection.entities.faulted.kubernetes
    assert checkout.changes


def test_unnamed_objects_are_unchanged_or_report_what_changed(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)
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

    [injection] = derive_ground_truth(tmp_path).injections

    observed = {
        obj.name: [(c.path, c.operation, c.before, c.after) for c in obj.changes]
        for obj in injection.entities.unchanged.kubernetes
    }
    assert observed == {
        "cart": [],
        "old": [("$", ChangeOperation.Removed, None, None)],
        "settings": [("$.data.mode", ChangeOperation.Changed, "a", "b")],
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

    [injection] = derive_ground_truth(tmp_path).injections

    assert [(o.kind, o.name, o.namespace, o.api_version) for o in injection.entities.deployed.kubernetes] == [
        ("Pod", "debug", "otel-demo", "v1")
    ]
    assert injection.entities.unchanged.kubernetes == []


def test_waiter_objects_are_reported_apart_from_unchanged(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)
    write_waiter(
        tmp_path,
        "scale-kubernetes-workload",
        entries=(
            entry("modified", "Deployment", "cart", paths=(REPLICAS,), root_cause=False),
            entry("modified", "Deployment", "cart", paths=(REPLICAS,), root_cause=False),
        ),
    )
    write_waiter(
        tmp_path,
        "restart-kubernetes-workload",
        phase="post-injection",
        entries=(
            entry("modified", "Deployment", "email", paths=("$.spec.template.metadata.annotations",), root_cause=False),
        ),
    )
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", replicas=0, ready=0)),
            (BEFORE, "ADDED", workload("cart")),
            ("2026-12-09 15:36:25 +0000 UTC", "MODIFIED", workload("cart", replicas=0)),
            (BEFORE, "ADDED", workload("email")),
            ("2026-12-09 15:36:30 +0000 UTC", "MODIFIED", workload("email", replicas=2)),
        ],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    assert [(o.kind, o.name) for o in injection.entities.waited.kubernetes] == [
        ("Deployment", "cart"),
        ("Deployment", "email"),
    ]
    assert injection.entities.unchanged.kubernetes == []
    assert [o.name for o in injection.entities.faulted.kubernetes] == ["checkout"]


def test_resolved_targets_of_the_record_name_the_solution_object(tmp_path: Path) -> None:
    target = resolved_target("Deployment", "checkout")
    assert target == {"apiVersion": "apps/v1", "kind": "Deployment", "name": "checkout", "namespace": "otel-demo"}
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "valkey-workload-out-of-memory",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
        targets=(target,),
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    [injection] = derive_ground_truth(tmp_path).injections

    assert len(injection.solutions) == 2
    for solution in injection.solutions:
        [step] = solution.steps
        assert (step.object.api_version, step.object.kind, step.object.name, step.object.namespace) == (
            "apps/v1",
            "Deployment",
            "checkout",
            "otel-demo",
        )


def test_the_companions_of_a_faulted_object_in_the_targets_catalog_are_impacted(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", replicas=0, ready=0)),
            (BEFORE, "ADDED", service("checkout")),
            (BEFORE, "ADDED", service("cart")),
            (BEFORE, "ADDED", workload("cart")),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, otel_demo_catalog()).injections

    assert [(o.api_version, o.kind, o.name, o.namespace) for o in injection.entities.impacted.kubernetes] == [
        ("v1", "Service", "checkout", "otel-demo")
    ]
    assert [o.name for o in injection.entities.faulted.kubernetes] == ["checkout"]
    # An impacted object is not reported again as unchanged.
    assert sorted((o.kind, o.name) for o in injection.entities.unchanged.kubernetes) == [
        ("Deployment", "cart"),
        ("Service", "cart"),
    ]


def test_the_target_of_the_record_impacts_its_companions_when_the_fault_has_no_entries(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(tmp_path, "deleted-kubernetes-service", targets=(resolved_target("Service", "checkout"),))
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout")), (BEFORE, "ADDED", service("checkout"))])

    [injection] = derive_ground_truth(tmp_path, otel_demo_catalog()).injections

    assert [(o.kind, o.name) for o in injection.entities.impacted.kubernetes] == [("Deployment", "checkout")]
    assert injection.entities.unchanged.kubernetes == []


def test_nothing_is_impacted_without_a_targets_catalog(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", replicas=0, ready=0)),
            (BEFORE, "ADDED", service("checkout")),
        ],
    )

    [injection] = derive_ground_truth(tmp_path).injections

    assert injection.entities.impacted.kubernetes == []
    assert [(o.kind, o.name) for o in injection.entities.unchanged.kubernetes] == [("Service", "checkout")]


def test_a_companion_the_catalog_does_not_list_or_in_another_namespace_is_not_impacted(tmp_path: Path) -> None:
    scale_checkout_to_zero(tmp_path)
    write_topology(
        tmp_path,
        [
            (BEFORE, "ADDED", workload("checkout")),
            (AFTER, "MODIFIED", workload("checkout", replicas=0, ready=0)),
            (BEFORE, "ADDED", service("checkout", namespace="other")),
            (BEFORE, "ADDED", {**workload("checkout"), "kind": "StatefulSet"}),
        ],
    )

    [injection] = derive_ground_truth(tmp_path, otel_demo_catalog()).injections

    assert injection.entities.impacted.kubernetes == []


def test_several_injections_are_ordered_and_do_not_report_each_others_objects(tmp_path: Path) -> None:
    # Written out of order on purpose. Group 1 has no end status, like a playbook that was stopped.
    write_group(tmp_path, 1)
    write_injection(tmp_path, "deleted-kubernetes-service", group=1, end=None)
    write_group(tmp_path, 0)
    write_injection(
        tmp_path,
        "corrupted-kubernetes-secret-credentials",
        index=1,
        entries=(entry("modified", "Secret", "valkey-credentials", paths=("$.data",), api_version="v1"),),
        targets=(ref("Secret", "valkey-credentials", api_version="v1"),),
    )
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=(entry("modified", "Deployment", "checkout", paths=(REPLICAS,)),),
        targets=(ref("Deployment", "checkout"),),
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

    ground_truth = derive_ground_truth(tmp_path)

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
        pytest.param(
            "2026-12-09T15:36:21.123456Z",
            datetime(2026, 12, 9, 15, 36, 21, 123456, tzinfo=UTC),
            id="iso-z-microseconds",
        ),
        pytest.param("2026-12-09T15:36:21+02:00", datetime(2026, 12, 9, 13, 36, 21, tzinfo=UTC), id="iso-offset"),
    ],
)
def test_parse_timestamp(text: str, expected: datetime) -> None:
    assert ITBenchGroundTruthGenerator.parse_timestamp(text) == expected


def test_parse_timestamp_rejects_other_text() -> None:
    with pytest.raises(ITBenchGroundTruthGeneratorError, match="Unrecognised timestamp"):
        ITBenchGroundTruthGenerator.parse_timestamp("yesterday")


def test_diff_uses_the_bracket_form_for_keys_that_are_not_identifiers() -> None:
    changes = ITBenchGroundTruthGenerator.diff_objects(
        {"metadata": {"annotations": {}}},
        {"metadata": {"annotations": {"example.com/owner": "team"}}},
    )

    assert [(c.path, c.operation) for c in changes] == [
        ("$.metadata.annotations['example.com/owner']", ChangeOperation.Added)
    ]


def test_diff_addresses_a_list_item_that_has_a_name_by_its_name() -> None:
    before = {"spec": {"containers": [{"image": "a", "name": "one"}, {"image": "b", "name": "two"}]}}
    after = {"spec": {"containers": [{"image": "b", "name": "two"}, {"image": "c", "name": "one"}]}}

    changes = ITBenchGroundTruthGenerator.diff_objects(before, after)

    assert [(c.path, c.before, c.after) for c in changes] == [("$.spec.containers[?(@.name=='one')].image", "a", "c")]


def test_diff_reports_a_list_item_that_was_added_or_removed_by_name() -> None:
    before = {"spec": {"containers": [{"name": "one"}, {"name": "gone"}]}}
    after = {"spec": {"containers": [{"name": "one"}, {"name": "new"}]}}

    changes = ITBenchGroundTruthGenerator.diff_objects(before, after)

    assert [(c.path, c.operation) for c in changes] == [
        ("$.spec.containers[?(@.name=='gone')]", ChangeOperation.Removed),
        ("$.spec.containers[?(@.name=='new')]", ChangeOperation.Added),
    ]


def test_diff_escapes_a_quote_in_a_name() -> None:
    changes = ITBenchGroundTruthGenerator.diff_objects(
        {"items": [{"name": "it's", "v": 1}]}, {"items": [{"name": "it's", "v": 2}]}
    )

    assert [c.path for c in changes] == ["$.items[?(@.name=='it\\'s')].v"]


def test_diff_uses_the_index_for_a_list_without_names() -> None:
    changes = ITBenchGroundTruthGenerator.diff_objects(
        {"spec": {"ports": [{"port": 1}]}}, {"spec": {"ports": [{"port": 2}]}}
    )

    assert [(c.path, c.before, c.after) for c in changes] == [("$.spec.ports[0].port", 1, 2)]


def test_diff_reports_lists_without_names_of_different_length_as_one_change() -> None:
    changes = ITBenchGroundTruthGenerator.diff_objects(
        {"spec": {"ports": [{"port": 1}]}}, {"spec": {"ports": [{"port": 1}, {"port": 2}]}}
    )

    assert [(c.path, c.before, c.after) for c in changes] == [
        ("$.spec.ports", [{"port": 1}], [{"port": 1}, {"port": 2}])
    ]


def test_no_records_fails(tmp_path: Path) -> None:
    with pytest.raises(ITBenchGroundTruthGeneratorError, match="No injection records found"):
        derive_ground_truth(tmp_path)


def test_a_group_without_a_summary_fails(tmp_path: Path) -> None:
    write_injection(tmp_path, "scaled-to-zero-kubernetes-workload")
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    with pytest.raises(ITBenchGroundTruthGeneratorError, match=r"has no summary\.json"):
        derive_ground_truth(tmp_path)


def test_an_injection_without_metadata_fails(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(tmp_path, "scaled-to-zero-kubernetes-workload")
    (tmp_path / "0-fault" / "0-scaled-to-zero-kubernetes-workload" / "metadata.json").unlink()
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    with pytest.raises(ITBenchGroundTruthGeneratorError, match="Invalid injection record"):
        derive_ground_truth(tmp_path)


def test_an_entry_with_an_unknown_key_fails(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(
        tmp_path,
        "scaled-to-zero-kubernetes-workload",
        entries=({**entry("modified", "Deployment", "checkout"), "surprise": 1},),
    )
    write_topology(tmp_path, [(BEFORE, "ADDED", workload("checkout"))])

    with pytest.raises(ITBenchGroundTruthGeneratorError, match="Invalid injection record"):
        derive_ground_truth(tmp_path)


def test_missing_topology_file_fails(tmp_path: Path) -> None:
    write_group(tmp_path)
    write_injection(tmp_path, "scaled-to-zero-kubernetes-workload")

    with pytest.raises(ITBenchGroundTruthGeneratorError, match=r"No topology file found at .*k8s_topology_objects"):
        derive_ground_truth(tmp_path)


def test_unreadable_row_fails_with_its_line_number(tmp_path: Path) -> None:
    directory = tmp_path / RECORDS_DIRECTORY
    directory.mkdir(parents=True)
    with gzip.open(directory / TOPOLOGY_FILE, "wt", encoding="utf-8") as handle:
        handle.write("Timestamp\tBody\n2026-12-09 15:15:47 +0000 UTC\tnot json\n")

    with pytest.raises(ITBenchGroundTruthGeneratorError, match="Unreadable topology row 2"):
        _ = ITBenchGroundTruthGenerator(tmp_path, fault_library).topology
