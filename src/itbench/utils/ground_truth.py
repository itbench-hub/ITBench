"""Derive the ground truth of one run from its injection records and exported Kubernetes topology rows.

Offline only: it reads files and never contacts a cluster. The injection records are the directories that
``itbench inject faults`` wrote to the local storage directory (``<group>-fault/``). The topology rows are the files
``itbench export records`` wrote to the same directory. Secret ``data`` holds the digests the topology recorder stored.
They are compared as they are and never decoded.
"""

import copy
import csv
import gzip
import json
import re

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from itbench.models.fault import FAULT_CATALOG, FaultSignals
from itbench.models.ground_truth import (
    GroundTruth,
    GroundTruthChange,
    GroundTruthChangeOperation,
    GroundTruthEntities,
    GroundTruthEntityGroup,
    GroundTruthFault,
    GroundTruthFaultedEntityGroup,
    GroundTruthFaultedKubernetesObject,
    GroundTruthField,
    GroundTruthInjection,
    GroundTruthObjectAction,
    GroundTruthSolution,
    GroundTruthSolutionAction,
    GroundTruthSolutionRating,
    GroundTruthSolutionStep,
    GroundTruthSolutionStrategy,
    GroundTruthSource,
    GroundTruthUnchangedEntityGroup,
    GroundTruthUnchangedKubernetesObject,
)
from itbench.models.injection_record import (
    InjectionRecordEntry,
    InjectionRecordMetadata,
    InjectionRecordStatus,
    InjectionRecordStatusType,
    InjectionRecordSummary,
    InjectionRecordWaiterPhase,
    WaiterRecordMetadata,
)
from itbench.models.kubernetes import KubernetesObject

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
_GROUP_DIRECTORY = re.compile(r"^(\d+)-fault$")
_INDEXED_DIRECTORY = re.compile(r"^(\d+)-(.+)$")
_ENTRY_FILE = re.compile(r"^(\d+)-entry\.json$")
_PLAIN_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_STATUS_PATH = re.compile(r"^\$\.status(?:$|[.\[])")

# Faults whose created object is a dev tool or harmful, so deleting it is the first fix. Decided in the plan, section 3.
# Not used while only the restore strategy ships: no delete path is generated.
_DELETE_IS_PREFERRED = frozenset(
    {("priority-kubernetes-workload-priority-preemption", "Deployment", "critical-data-collector")}
)

# Faults whose state lives outside Kubernetes objects (class E). Their solutions are static evaluator-side data: an id
# and a description for each, acting on the first target the record names.
_STATIC_SOLUTIONS: dict[str, list[tuple[str, str]]] = {
    "valkey-workload-out-of-memory": [
        (
            "restart-valkey",
            "Restart the Valkey pod. maxmemory and maxmemory-policy are runtime settings, "
            "so a restart returns them to the configured values.",
        ),
        (
            "reset-valkey-settings",
            "Run valkey-cli CONFIG SET maxmemory and CONFIG SET maxmemory-policy back to their original values. "
            "The original values are not recorded.",
        ),
    ],
}

type ObjectKey = tuple[str, str | None, str]


class GroundTruthError(Exception):
    """Raised when the exported data cannot be read."""


@dataclass(frozen=True)
class RecordedRun:
    """What the files of one injection or waiter directory say, merged."""

    entries: list[InjectionRecordEntry]
    ended: datetime | None
    started: datetime
    status: InjectionRecordStatusType


@dataclass(frozen=True)
class RecordedInjection:
    """One ``<index>-<fault id>/`` directory."""

    metadata: InjectionRecordMetadata
    run: RecordedRun


@dataclass(frozen=True)
class RecordedWaiter:
    """One ``<index>-<waiter id>/`` directory of a phase."""

    metadata: WaiterRecordMetadata
    run: RecordedRun


@dataclass(frozen=True)
class RecordedFault:
    """One ``<group>-fault/`` directory. It ends when the last of its summaries ended."""

    ended: datetime
    group: int
    injections: list[RecordedInjection]
    waiters: list[RecordedWaiter]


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


def _read[T: BaseModel](path: Path, model: type[T]) -> T:
    try:
        return model.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise GroundTruthError(f"Invalid injection record {path}: {exc}") from exc


def _numbered(directory: Path, pattern: re.Pattern[str], *, directories: bool) -> list[tuple[int, Path]]:
    """The children of *directory* whose name matches *pattern*, with the number it starts with, in that order."""
    found = []
    for path in directory.iterdir():
        match = pattern.match(path.name)
        if match and path.is_dir() == directories:
            found.append((int(match[1]), path))
    return sorted(found)


def _read_run(directory: Path) -> RecordedRun:
    started = _read(directory / "0-status.json", InjectionRecordStatus)
    end_path = directory / "1-status.json"
    ended = _read(end_path, InjectionRecordStatus) if end_path.is_file() else None
    return RecordedRun(
        entries=[_read(path, InjectionRecordEntry) for _, path in _numbered(directory, _ENTRY_FILE, directories=False)],
        ended=_utc(ended.timestamp) if ended else None,
        started=_utc(started.timestamp),
        status=ended.status if ended else started.status,
    )


def _read_group(directory: Path, group: int) -> RecordedFault:
    # A failed pre-injection waiter stops a group before the faults summary is written, so use the ones that exist.
    candidates = [
        directory / "summary.json",
        directory / InjectionRecordWaiterPhase.PreInjection.value / "summary.json",
        directory / InjectionRecordWaiterPhase.PostInjection.value / "summary.json",
    ]
    summaries = [path for path in candidates if path.is_file()]
    if not summaries:
        raise GroundTruthError(
            f"The injection record {directory} has no summary.json, so the end of the group is unknown."
        )
    injections = [
        RecordedInjection(metadata=_read(path / "metadata.json", InjectionRecordMetadata), run=_read_run(path))
        for _, path in _numbered(directory, _INDEXED_DIRECTORY, directories=True)
    ]
    waiters = []
    for phase in (InjectionRecordWaiterPhase.PreInjection, InjectionRecordWaiterPhase.PostInjection):
        phase_directory = directory / phase.value
        if phase_directory.is_dir():
            waiters += [
                RecordedWaiter(metadata=_read(path / "metadata.json", WaiterRecordMetadata), run=_read_run(path))
                for _, path in _numbered(phase_directory, _INDEXED_DIRECTORY, directories=True)
            ]
    ended = max(_read(path, InjectionRecordSummary).ended for path in summaries)
    return RecordedFault(ended=ended, group=group, injections=injections, waiters=waiters)


def read_groups(root: Path) -> list[RecordedFault]:
    """Read the ``<group>-fault`` directories under *root*, ordered by group."""
    found = _numbered(root, _GROUP_DIRECTORY, directories=True)
    if not found:
        raise GroundTruthError(f"No injection records found in {root}.")
    return [_read_group(path, group) for group, path in found]


def _object_key(obj: dict[str, Any]) -> ObjectKey | None:
    metadata = obj.get("metadata") or {}
    kind, name = obj.get("kind"), metadata.get("name")
    if not kind or not name:
        return None
    return kind, metadata.get("namespace") or None, name


def _entry_key(entry: InjectionRecordEntry) -> ObjectKey:
    return entry.object.kind, entry.object.namespace, entry.object.name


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


def _quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'")


def _key_path(path: str, key: str) -> str:
    """Append a map key to a JSONPath, in the bracket form unless it is a plain identifier."""
    return f"{path}.{key}" if _PLAIN_KEY.match(key) else f"{path}['{_quote(key)}']"


def _item_path(path: str, name: str) -> str:
    """Append a list item that has a name to a JSONPath."""
    return f"{path}[?(@.name=='{_quote(name)}')]"


def _named(items: list[Any]) -> dict[str, Any] | None:
    """The items by name, or None when the list is not made of dicts with unique names."""
    named: dict[str, Any] = {}
    for item in items:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or name in named:
            return None
        named[name] = item
    return named


def _walk(before: Any, after: Any, path: str, changes: list[GroundTruthChange]) -> None:
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            _walk_child(before, after, key, _key_path(path, key), changes)
    elif isinstance(before, list) and isinstance(after, list):
        old, new = _named(before), _named(after)
        if old is not None and new is not None:
            for name in [*old, *(name for name in new if name not in old)]:
                _walk_child(old, new, name, _item_path(path, name), changes)
        elif len(before) == len(after):
            for index, (old_item, new_item) in enumerate(zip(before, after, strict=True)):
                _walk(old_item, new_item, f"{path}[{index}]", changes)
        else:
            changes.append(
                GroundTruthChange(path=path, operation=GroundTruthChangeOperation.Changed, before=before, after=after)
            )
    elif before != after:
        changes.append(
            GroundTruthChange(path=path, operation=GroundTruthChangeOperation.Changed, before=before, after=after)
        )


def _walk_child(
    before: dict[str, Any], after: dict[str, Any], key: str, child: str, changes: list[GroundTruthChange]
) -> None:
    if key not in after:
        changes.append(GroundTruthChange(path=child, operation=GroundTruthChangeOperation.Removed, before=before[key]))
    elif key not in before:
        changes.append(GroundTruthChange(path=child, operation=GroundTruthChangeOperation.Added, after=after[key]))
    else:
        _walk(before[key], after[key], child, changes)


def diff_objects(
    before: dict[str, Any], after: dict[str, Any], *, skip_status: bool = False
) -> list[GroundTruthChange]:
    """Return the field-level differences between two objects as JSONPaths, without the fields that vary."""
    old, new = _strip(before), _strip(after)
    if skip_status:
        old.pop("status", None)
        new.pop("status", None)
    changes: list[GroundTruthChange] = []
    _walk(old, new, "$", changes)
    return changes


def _is_under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith((f"{prefix}.", f"{prefix}["))


def _related(change: str, recorded: str) -> bool:
    """Whether a changed path and a recorded path name the same field, or one contains the other."""
    return _is_under(change, recorded) or _is_under(recorded, change)


def _split(
    changes: list[GroundTruthChange], paths: list[str]
) -> tuple[list[GroundTruthChange], list[GroundTruthChange], list[str]]:
    """Split the changes into injected and observed, and list the recorded paths that no change matches."""
    if not paths:
        return changes, [], []
    injected = [change for change in changes if any(_related(change.path, path) for path in paths)]
    observed = [change for change in changes if change not in injected]
    unmatched = [path for path in paths if not any(_related(change.path, path) for change in changes)]
    return injected, observed, unmatched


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


def _restore_step(ref: KubernetesObject, changes: list[GroundTruthChange]) -> GroundTruthSolutionStep | None:
    """Invert the injected changes outside ``status``. Status follows from the spec, so it cannot be set back."""
    spec = [change for change in changes if not _STATUS_PATH.match(change.path)]
    fields = [
        GroundTruthField(path=change.path, value=change.before)
        for change in spec
        if change.operation != GroundTruthChangeOperation.Added
    ]
    unset = [change.path for change in spec if change.operation == GroundTruthChangeOperation.Added]
    if not fields and not unset:
        return None
    if ref.kind == "Secret":
        description = (
            f"Restore the data of the Secret {ref.name} to its value before the injection. "
            "The fields hold the recorded digests of those values, not the values."
        )
    else:
        description = f"Set the changed fields of the {ref.kind} {ref.name} back to their values before the injection."
    return GroundTruthSolutionStep(
        action=GroundTruthSolutionAction.Restore, description=description, object=ref, fields=fields, unset=unset
    )


def _faulted_object(
    entries: list[InjectionRecordEntry], rows: list[TopologyRow], start: datetime, end: datetime
) -> tuple[GroundTruthFaultedKubernetesObject, GroundTruthSolutionStep | None]:
    """Build the faulted object of all the entries that name it, and the step that undoes it."""
    ref = entries[0].object
    types = {entry.action.type for entry in entries}
    if GroundTruthObjectAction.Created in types:
        action = GroundTruthObjectAction.Created
    elif GroundTruthObjectAction.Deleted in types:
        action = GroundTruthObjectAction.Deleted
    else:
        action = GroundTruthObjectAction.Modified
    paths = list(dict.fromkeys(path for entry in entries for path in entry.action.paths))
    root_cause = any(entry.root_cause for entry in entries)

    before, after = _latest(rows, start), _latest(rows, end)
    changes: list[GroundTruthChange] = []
    observed: list[GroundTruthChange] = []
    unmatched: list[str] = []
    step: GroundTruthSolutionStep | None = None
    if action == GroundTruthObjectAction.Modified:
        diff = []
        if before and after and "DELETED" not in (before.type, after.type):
            diff = diff_objects(before.object, after.object)
        changes, observed, unmatched = _split(diff, paths)
        step = _restore_step(ref, changes)
    elif action == GroundTruthObjectAction.Deleted:
        deleted = [row for row in rows if start < row.time <= end and row.type == "DELETED"]
        last = deleted[-1] if deleted else before
        if last:
            changes = [GroundTruthChange(path="$", operation=GroundTruthChangeOperation.Removed)]
            step = GroundTruthSolutionStep(
                action=GroundTruthSolutionAction.Recreate,
                description=f"Create the {ref.kind} {ref.name} again from its last recorded state.",
                object=ref,
                manifest=_manifest(last.object),
            )
    else:
        step = GroundTruthSolutionStep(
            action=GroundTruthSolutionAction.Update,
            description=f"Correct the {ref.kind} {ref.name} so that it no longer causes the fault.",
            object=ref,
        )
    faulted = GroundTruthFaultedKubernetesObject(
        apiVersion=ref.api_version,
        kind=ref.kind,
        name=ref.name,
        namespace=ref.namespace,
        action=action,
        changes=changes,
        observed_changes=observed,
        paths=paths,
        root_cause=root_cause,
        unmatched_paths=unmatched,
    )
    return faulted, step if root_cause else None


def _solutions(
    fault_id: str, targets: list[KubernetesObject], steps: list[GroundTruthSolutionStep]
) -> list[GroundTruthSolution]:
    """The solutions of an injection. Only the restore strategy and the static data of class E exist."""
    if fault_id in _STATIC_SOLUTIONS:
        return [
            GroundTruthSolution(
                id=solution_id,
                rating=GroundTruthSolutionRating.Preferred,
                steps=[
                    GroundTruthSolutionStep(
                        action=GroundTruthSolutionAction.Update, description=description, object=targets[0]
                    )
                ],
                strategy=GroundTruthSolutionStrategy.Static,
            )
            for solution_id, description in _STATIC_SOLUTIONS[fault_id]
            if targets
        ]
    if not steps:
        return []
    return [
        GroundTruthSolution(
            id="restore",
            rating=GroundTruthSolutionRating.Preferred,
            steps=steps,
            strategy=GroundTruthSolutionStrategy.Restore,
        )
    ]


def _reference(obj: dict[str, Any], key: ObjectKey) -> dict[str, Any]:
    kind, namespace, name = key
    return {"apiVersion": obj.get("apiVersion") or "v1", "kind": kind, "name": name, "namespace": namespace}


def _is_owned(rows: list[TopologyRow]) -> bool:
    return any((row.object.get("metadata") or {}).get("ownerReferences") for row in rows)


def _derive_injection(
    injection: RecordedInjection, group: RecordedFault, topology: Topology, named: set[ObjectKey]
) -> GroundTruthInjection:
    fault = GroundTruthFault(
        group=injection.metadata.fault.group, id=injection.metadata.fault.id, index=injection.metadata.fault.index
    )
    catalog = FAULT_CATALOG.get(fault.id)
    signals = catalog.signals if catalog else FaultSignals()
    run = injection.run
    if run.status != InjectionRecordStatusType.Completed:
        return GroundTruthInjection(ended=run.ended, fault=fault, finished=False, signals=signals, started=run.started)

    start, end = run.started, group.ended
    grouped: dict[ObjectKey, list[InjectionRecordEntry]] = defaultdict(list)
    for entry in run.entries:
        grouped[_entry_key(entry)].append(entry)
    faulted: list[GroundTruthFaultedKubernetesObject] = []
    steps: list[GroundTruthSolutionStep] = []
    for key, entries in grouped.items():
        obj, step = _faulted_object(entries, topology.rows.get(key, []), start, end)
        faulted.append(obj)
        if step:
            steps.append(step)
    targets = [target.kubernetes for target in injection.metadata.targets]

    waited: dict[ObjectKey, KubernetesObject] = {}
    for waiter in group.waiters:
        for entry in waiter.run.entries:
            if _entry_key(entry) not in grouped:
                waited.setdefault(_entry_key(entry), entry.object)

    namespaces = {
        item.namespace
        for item in (*(entry.object for entry in run.entries), *targets, *waited.values())
        if item.namespace
    }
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
            changes = [GroundTruthChange(path="$", operation=GroundTruthChangeOperation.Removed)]
        else:
            changes = diff_objects(before.object, after.object, skip_status=True)
        unchanged.append(
            GroundTruthUnchangedKubernetesObject.model_validate({**_reference(after.object, key), "changes": changes})
        )

    return GroundTruthInjection(
        ended=run.ended,
        entities=GroundTruthEntities(
            faulted=GroundTruthFaultedEntityGroup(kubernetes=faulted),
            deployed=GroundTruthEntityGroup(kubernetes=deployed),
            unchanged=GroundTruthUnchangedEntityGroup(kubernetes=unchanged),
            waited=GroundTruthEntityGroup(kubernetes=list(waited.values())),
        ),
        fault=fault,
        finished=True,
        signals=signals,
        solutions=_solutions(fault.id, targets, steps),
        started=run.started,
    )


def derive_ground_truth(root: Path) -> GroundTruth:
    """Derive the ground truth of the run recorded under *root*.

    The state of an object before an injection is its latest row at or before the start of the injection. The state
    after is its latest row at or before the end of the fault group, which is written after the post-injection waiters.
    """
    groups = read_groups(root)
    topology = read_topology(root)
    named: set[ObjectKey] = set()
    for group in groups:
        for injection in group.injections:
            named.update(_entry_key(entry) for entry in injection.run.entries)
            named.update(
                (target.kubernetes.kind, target.kubernetes.namespace, target.kubernetes.name)
                for target in injection.metadata.targets
            )
        for waiter in group.waiters:
            named.update(_entry_key(entry) for entry in waiter.run.entries)
    return GroundTruth(
        injections=[
            _derive_injection(injection, group, topology, named) for group in groups for injection in group.injections
        ],
        source=GroundTruthSource(snapshot=topology.snapshot, newest_row_at=topology.newest_row_at),
    )
