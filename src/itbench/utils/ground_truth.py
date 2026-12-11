"""Derive the ground truth of one run from exported injection records and Kubernetes topology rows.

Offline only: it reads the files ``itbench export records`` wrote and never contacts a cluster. Secret ``data`` holds
the digests the topology recorder stored. They are compared as they are and never decoded.
"""

import copy
import csv
import gzip
import json
import re

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from pydantic import ValidationError

from itbench.models.fault import FAULT_CATALOG, FaultSignals
from itbench.models.ground_truth import (
    GroundTruth,
    GroundTruthChange,
    GroundTruthChangeOperation,
    GroundTruthEntities,
    GroundTruthEntityGroup,
    GroundTruthFaultedEntityGroup,
    GroundTruthFaultedKubernetesObject,
    GroundTruthField,
    GroundTruthInjection,
    GroundTruthObjectAction,
    GroundTruthSolution,
    GroundTruthSolutionAction,
    GroundTruthSolutionRating,
    GroundTruthSource,
    GroundTruthUnchangedEntityGroup,
    GroundTruthUnchangedKubernetesObject,
)
from itbench.models.injection_record import InjectionRecord, InjectionRecordObject
from itbench.models.kubernetes import KubernetesObject

RECORDS_DIRECTORY = Path("itbench-injections") / "records"
SNAPSHOTS_DIRECTORY = Path("itbench-clickhouse-records") / "records" / "snapshots"
TOPOLOGY_FILE = "k8s_topology_objects.tsv.gz"

# Fields that vary between runs or change on every rollout. Decided in ground-truth-plan.md, section 3.
_IGNORED_FIELDS = (
    ("metadata", "generation"),
    ("metadata", "resourceVersion"),
    ("metadata", "managedFields"),
    ("metadata", "annotations", "deployment.kubernetes.io/revision"),
    ("status", "observedGeneration"),
)
_CONDITION_TIMES = ("lastHeartbeatTime", "lastProbeTime", "lastTransitionTime", "lastUpdateTime")

_DIGEST = re.compile(r"^[0-9a-f]{128}$")
_GO_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}(?:\.\d+)?)(?: \+0000)?(?: UTC)?$")
_STATUS_PATH = re.compile(r"^status(?:$|[.\[])")

# Faults whose created object is a dev tool or harmful, so deleting it is the first fix. Decided in the plan, section 3.
_DELETE_IS_PREFERRED = frozenset(
    {("priority-kubernetes-workload-priority-preemption", "Deployment", "critical-data-collector")}
)

# Faults whose state lives outside Kubernetes objects (class E). Their solutions are static evaluator-side data,
# attached to the targets the record names. The created Job is not a fix by itself, so it gets no solution.
_STATIC_SOLUTIONS: dict[str, list[GroundTruthSolution]] = {
    "valkey-workload-out-of-memory": [
        GroundTruthSolution(
            action=GroundTruthSolutionAction.Update,
            description=(
                "Restart the Valkey pod. maxmemory and maxmemory-policy are runtime settings, "
                "so a restart returns them to the configured values."
            ),
            rating=GroundTruthSolutionRating.Preferred,
        ),
        GroundTruthSolution(
            action=GroundTruthSolutionAction.Update,
            description=(
                "Run valkey-cli CONFIG SET maxmemory and CONFIG SET maxmemory-policy back to their original values. "
                "The original values are not recorded."
            ),
            rating=GroundTruthSolutionRating.Preferred,
        ),
    ],
}

type ObjectKey = tuple[str, str | None, str]


class GroundTruthError(Exception):
    """Raised when the exported data cannot be read."""


@dataclass(frozen=True)
class TopologyRow:
    """One row of the topology table: an object as the collector saw it at a time."""

    time: datetime
    type: str
    object: dict[str, Any]


@dataclass(frozen=True)
class Topology:
    """The rows of the last topology snapshot, grouped by object."""

    snapshot: str
    newest_row_at: datetime | None
    rows: dict[ObjectKey, list[TopologyRow]]


def parse_timestamp(text: str) -> datetime:
    """Parse an ISO 8601 time or the form Go prints for a ``time.Time`` (``%v``) as UTC."""
    text = text.strip()
    match = _GO_TIME.match(text)
    candidate = f"{match[1]}T{match[2]}+00:00" if match else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        raise GroundTruthError(f"Unrecognised timestamp {text!r}.") from None
    return _utc(parsed)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _object_key(obj: dict[str, Any]) -> ObjectKey | None:
    metadata = obj.get("metadata") or {}
    kind, name = obj.get("kind"), metadata.get("name")
    if not kind or not name:
        return None
    return kind, metadata.get("namespace") or None, name


def _redact_secret(obj: dict[str, Any]) -> dict[str, Any]:
    """Keep only recorded digests in a Secret. Anything else, such as plaintext that was not hashed, is dropped."""
    if obj.get("kind") != "Secret":
        return obj
    for field in ("data", "stringData"):
        values = obj.get(field)
        if isinstance(values, dict):
            obj[field] = {
                key: value if isinstance(value, str) and _DIGEST.match(value) else "<redacted>"
                for key, value in values.items()
            }
    return obj


def read_records(root: Path) -> list[InjectionRecord]:
    """Read the injection records under *root*, ordered by fault group and index."""
    directory = root / RECORDS_DIRECTORY
    paths = sorted(directory.glob("injection-*.yaml"))
    if not paths:
        raise GroundTruthError(f"No injection records found in {directory}.")
    records = []
    for path in paths:
        try:
            records.append(InjectionRecord.model_validate(yaml.safe_load(path.read_text(encoding="utf-8"))))
        except (yaml.YAMLError, ValidationError) as exc:
            raise GroundTruthError(f"Invalid injection record {path.name}: {exc}") from exc
    return sorted(records, key=lambda record: (record.fault.group, record.fault.index))


def read_topology(root: Path) -> Topology:
    """Read the topology rows of the last snapshot under *root*. Each snapshot repeats the rows of the earlier ones."""
    snapshots = root / SNAPSHOTS_DIRECTORY
    names = sorted(path.name for path in snapshots.iterdir() if path.is_dir()) if snapshots.is_dir() else []
    if not names:
        raise GroundTruthError(f"No topology snapshot found in {snapshots}.")
    path = snapshots / names[-1] / TOPOLOGY_FILE
    if not path.is_file():
        raise GroundTruthError(f"The last topology snapshot has no {TOPOLOGY_FILE}: {path}.")

    csv.field_size_limit(2**30)
    rows: dict[ObjectKey, list[TopologyRow]] = defaultdict(list)
    newest: datetime | None = None
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for number, line in enumerate(csv.DictReader(handle, delimiter="\t"), start=2):
            try:
                time = parse_timestamp(line["Timestamp"])
                body = json.loads(line["Body"])
                obj = body["object"]
            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                raise GroundTruthError(f"Unreadable topology row {number} in {path}: {type(exc).__name__}.") from None
            key = _object_key(obj)
            if key is None:
                continue
            rows[key].append(TopologyRow(time=time, type=str(body.get("type", "")), object=_redact_secret(obj)))
            newest = time if newest is None else max(newest, time)
    for key_rows in rows.values():
        key_rows.sort(key=lambda row: row.time)
    return Topology(snapshot=names[-1], newest_row_at=newest, rows=dict(rows))


def _strip(obj: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of *obj* without the fields that vary between runs."""
    clean = copy.deepcopy(obj)
    for *parents, leaf in _IGNORED_FIELDS:
        node: Any = clean
        for parent in parents:
            node = node.get(parent) if isinstance(node, dict) else None
        if isinstance(node, dict):
            node.pop(leaf, None)
    conditions = (clean.get("status") or {}).get("conditions")
    if isinstance(conditions, list):
        for condition in conditions:
            if isinstance(condition, dict):
                for key in _CONDITION_TIMES:
                    condition.pop(key, None)
    return clean


def _join(path: str, key: str) -> str:
    if "." in key or "[" in key:
        return f'{path}["{key}"]'
    return f"{path}.{key}" if path else key


def _walk(before: Any, after: Any, path: str, changes: list[GroundTruthChange]) -> None:
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            child = _join(path, key)
            if key not in after:
                changes.append(
                    GroundTruthChange(path=child, operation=GroundTruthChangeOperation.Removed, before=before[key])
                )
            elif key not in before:
                changes.append(
                    GroundTruthChange(path=child, operation=GroundTruthChangeOperation.Added, after=after[key])
                )
            else:
                _walk(before[key], after[key], child, changes)
    elif isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        for index, (old, new) in enumerate(zip(before, after, strict=True)):
            _walk(old, new, f"{path}[{index}]", changes)
    elif before != after:
        changes.append(
            GroundTruthChange(path=path, operation=GroundTruthChangeOperation.Changed, before=before, after=after)
        )


def diff_objects(
    before: dict[str, Any], after: dict[str, Any], *, skip_status: bool = False
) -> list[GroundTruthChange]:
    """Return the field-level differences between two objects, without the fields that vary between runs."""
    old, new = _strip(before), _strip(after)
    if skip_status:
        old.pop("status", None)
        new.pop("status", None)
    changes: list[GroundTruthChange] = []
    _walk(old, new, "", changes)
    return changes


def _latest(rows: list[TopologyRow], at: datetime) -> TopologyRow | None:
    found = None
    for row in rows:
        if row.time > at:
            break
        found = row
    return found


def _manifest(obj: dict[str, Any]) -> dict[str, Any]:
    manifest = _strip(obj)
    manifest.pop("status", None)
    metadata = manifest.get("metadata")
    if isinstance(metadata, dict):
        for key in ("creationTimestamp", "uid"):
            metadata.pop(key, None)
    return manifest


def _restore_solutions(kind: str, changes: list[GroundTruthChange]) -> list[GroundTruthSolution]:
    """Invert the changes outside ``status``. Status follows from the spec, so it cannot be set back."""
    spec = [change for change in changes if not _STATUS_PATH.match(change.path)]
    fields = [
        GroundTruthField(path=change.path, value=change.before)
        for change in spec
        if change.operation != GroundTruthChangeOperation.Added
    ]
    unset = [change.path for change in spec if change.operation == GroundTruthChangeOperation.Added]
    if not fields and not unset:
        return []
    if kind == "Secret":
        description = (
            "Restore the Secret data to its value before the injection. "
            "The fields hold the recorded digests of those values, not the values."
        )
    else:
        description = "Set the changed fields back to their values before the injection."
    return [
        GroundTruthSolution(
            action=GroundTruthSolutionAction.Restore,
            description=description,
            rating=GroundTruthSolutionRating.Preferred,
            fields=fields,
            unset=unset,
        )
    ]


def _created_solutions(fault_id: str, kind: str, name: str) -> list[GroundTruthSolution]:
    if fault_id in _STATIC_SOLUTIONS:
        return []
    delete = GroundTruthSolution(
        action=GroundTruthSolutionAction.Delete,
        description=f"Delete the {kind} {name}.",
        rating=GroundTruthSolutionRating.Preferred,
    )
    if (fault_id, kind, name) in _DELETE_IS_PREFERRED:
        return [delete]
    return [
        GroundTruthSolution(
            action=GroundTruthSolutionAction.Update,
            description=f"Correct the {kind} {name} so that it no longer causes the fault.",
            rating=GroundTruthSolutionRating.Preferred,
        ),
        delete.model_copy(update={"rating": GroundTruthSolutionRating.Nonpreferred}),
    ]


def _faulted_object(
    item: InjectionRecordObject, rows: list[TopologyRow], start: datetime, end: datetime, fault_id: str
) -> GroundTruthFaultedKubernetesObject:
    before, after = _latest(rows, start), _latest(rows, end)
    changes: list[GroundTruthChange] = []
    solutions: list[GroundTruthSolution] = []
    if item.action == GroundTruthObjectAction.Created:
        solutions = _created_solutions(fault_id, item.kind, item.name)
    elif item.action == GroundTruthObjectAction.Modified:
        if before and after and "DELETED" not in (before.type, after.type):
            changes = diff_objects(before.object, after.object)
            solutions = _restore_solutions(item.kind, changes)
    else:
        deleted = [row for row in rows if start < row.time <= end and row.type == "DELETED"]
        last = deleted[-1] if deleted else before
        if last:
            changes = [GroundTruthChange(path="", operation=GroundTruthChangeOperation.Removed)]
            solutions = [
                GroundTruthSolution(
                    action=GroundTruthSolutionAction.Recreate,
                    description=f"Create the {item.kind} {item.name} again from its last recorded state.",
                    rating=GroundTruthSolutionRating.Preferred,
                    manifest=_manifest(last.object),
                )
            ]
    return GroundTruthFaultedKubernetesObject(
        apiVersion=item.api_version,
        kind=item.kind,
        name=item.name,
        namespace=item.namespace,
        action=item.action,
        changes=changes,
        solutions=solutions,
    )


def _reference(obj: dict[str, Any], key: ObjectKey) -> dict[str, Any]:
    kind, namespace, name = key
    return {"apiVersion": obj.get("apiVersion") or "v1", "kind": kind, "name": name, "namespace": namespace}


def _is_owned(rows: list[TopologyRow]) -> bool:
    return any((row.object.get("metadata") or {}).get("ownerReferences") for row in rows)


def _derive_injection(
    record: InjectionRecord, topology: Topology, buffer: timedelta, named: set[ObjectKey]
) -> GroundTruthInjection:
    fault = FAULT_CATALOG.get(record.fault.id)
    signals = fault.signals if fault else FaultSignals()
    start = _utc(record.created_at)
    if not record.objects:
        return GroundTruthInjection(fault=record.fault, finished=False, started_at=start, signals=signals)

    last_update = max((_utc(time) for time in record.updated_at), default=start)
    end = last_update + buffer
    faulted = [
        _faulted_object(
            item, topology.rows.get((item.kind, item.namespace, item.name), []), start, end, record.fault.id
        )
        for item in record.objects
    ]
    for target in record.targets if record.fault.id in _STATIC_SOLUTIONS else []:
        faulted.append(
            GroundTruthFaultedKubernetesObject(
                apiVersion=target.api_version,
                kind=target.kind,
                name=target.name,
                namespace=target.namespace,
                action=GroundTruthObjectAction.Modified,
                solutions=_STATIC_SOLUTIONS[record.fault.id],
            )
        )

    namespaces = {item.namespace for item in (*record.objects, *record.targets) if item.namespace}
    unchanged: list[GroundTruthUnchangedKubernetesObject] = []
    deployed: list[KubernetesObject] = []
    for key, rows in sorted(topology.rows.items(), key=lambda entry: (entry[0][0], entry[0][1] or "", entry[0][2])):
        if key[1] not in namespaces or key in named or key[0] == "Event" or _is_owned(rows):
            continue
        before, after = _latest(rows, start), _latest(rows, end)
        if before is None:
            first = rows[0]
            if first.type == "ADDED" and start < first.time <= end:
                deployed.append(KubernetesObject.model_validate(_reference(first.object, key)))
            continue
        if before.type == "DELETED" or after is None:
            continue
        if after.type == "DELETED":
            changes = [GroundTruthChange(path="", operation=GroundTruthChangeOperation.Removed)]
        else:
            changes = diff_objects(before.object, after.object, skip_status=True)
        unchanged.append(
            GroundTruthUnchangedKubernetesObject.model_validate({**_reference(after.object, key), "changes": changes})
        )

    return GroundTruthInjection(
        ended_at=last_update,
        entities=GroundTruthEntities(
            faulted=GroundTruthFaultedEntityGroup(kubernetes=faulted),
            deployed=GroundTruthEntityGroup(kubernetes=deployed),
            unchanged=GroundTruthUnchangedEntityGroup(kubernetes=unchanged),
        ),
        fault=record.fault,
        finished=True,
        signals=signals,
        started_at=start,
    )


def derive_ground_truth(root: Path, buffer: timedelta) -> GroundTruth:
    """Derive the ground truth of the run exported under *root*.

    The state of an object after an injection is its latest row at or before the last update of the record
    plus *buffer*, not the last row in the table.
    """
    records = read_records(root)
    topology = read_topology(root)
    named = {
        (item.kind, item.namespace, item.name) for record in records for item in (*record.objects, *record.targets)
    }
    return GroundTruth(
        injections=[_derive_injection(record, topology, buffer, named) for record in records],
        source=GroundTruthSource(snapshot=topology.snapshot, newest_row_at=topology.newest_row_at),
    )
