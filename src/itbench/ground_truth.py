"""Derive the ground truth of one trial from its injection records and exported Kubernetes topology rows.

Offline only: it reads files and never contacts a cluster. The injection records are the directories that
``itbench inject faults`` wrote to the trial directory (``<group>-fault/``). The topology rows are the files
``itbench export records`` wrote to the same directory. Secret ``data`` holds the digests the topology recorder stored.
They are compared as they are and never decoded.
"""

import copy
import csv
import gzip
import json
import re

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from itbench.models.entries.fault import ITBenchLibraryFaultEntry, Signals
from itbench.models.entries.targets import ITBenchLibraryTargetsEntry
from itbench.models.kubernetes import KubernetesObject
from itbench.models.records import ground_truth, injection_record

RECORDS_DIRECTORY = Path("itbench-clickhouse-records") / "records"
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

# Kinds of an application's targets catalog that belong to one component and share its name, such as the Deployment and
# the Service of the same service. A fault on one of them impacts the others.
_COMPANION_KINDS = ("Deployment", "StatefulSet", "DaemonSet", "Service", "HorizontalPodAutoscaler")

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


class ITBenchGroundTruthGeneratorError(Exception):
    """Raised when the exported data cannot be read."""


@dataclass(frozen=True)
class TopologyRow:
    """One row of the topology table: an object as the collector saw it at a time."""

    time: datetime
    type: str
    object: dict[str, Any]


@dataclass(frozen=True)
class Topology:
    """The rows of the topology dump, grouped by object."""

    newest_row_at: datetime | None
    rows: dict[ObjectKey, list[TopologyRow]]


class ITBenchGroundTruthGenerator:
    """Derives the ground truth of the trial recorded in *trial_directory*.

    The state of an object before an injection is its latest row at or before the start of the injection. The state
    after is its latest row at or before the end of the fault group, which is written after the post-injection waiters.

    The result is derived for one trial, because the names of the objects differ between trials. It must not be cached
    per scenario. *faults* gives the signals of the fault of each injection. A fault it does not hold has no signals.
    The records and the topology are read once, on first use, so build a new generator to read the directory again.
    """

    def __init__(
        self,
        trial_directory: Path,
        faults: Mapping[str, ITBenchLibraryFaultEntry],
        targets: Mapping[str, ITBenchLibraryTargetsEntry] | None = None,
    ) -> None:
        self._directory = trial_directory
        self._faults = faults
        self._catalog = targets or {}

    @staticmethod
    def parse_timestamp(text: str) -> datetime:
        """Parse an ISO 8601 time or the form Go prints for a ``time.Time`` (``%v``) as UTC."""
        text = text.strip()
        match = _GO_TIME.match(text)
        candidate = f"{match[1]}T{match[2]}+00:00" if match else text
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            raise ITBenchGroundTruthGeneratorError(f"Unrecognised timestamp {text!r}.") from None
        return ITBenchGroundTruthGenerator._utc(parsed)

    @staticmethod
    def diff_objects(
        before: dict[str, Any], after: dict[str, Any], *, skip_status: bool = False
    ) -> list[ground_truth.Change]:
        """Return the field-level differences between two objects as JSONPaths, without the fields that vary."""
        old, new = ITBenchGroundTruthGenerator._strip(before), ITBenchGroundTruthGenerator._strip(after)
        if skip_status:
            old.pop("status", None)
            new.pop("status", None)
        changes: list[ground_truth.Change] = []
        ITBenchGroundTruthGenerator._walk(old, new, "$", changes)
        return changes

    @staticmethod
    def _utc(value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    @staticmethod
    def _read[T: BaseModel](path: Path, model: type[T]) -> T:
        try:
            return model.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            raise ITBenchGroundTruthGeneratorError(f"Invalid injection record {path}: {exc}") from exc

    @staticmethod
    def _numbered(directory: Path, pattern: re.Pattern[str], *, directories: bool) -> list[tuple[int, Path]]:
        """The children of *directory* whose name matches *pattern*, with the number it starts with, in that order."""
        found = []
        for path in directory.iterdir():
            match = pattern.match(path.name)
            if match and path.is_dir() == directories:
                found.append((int(match[1]), path))
        return sorted(found)

    @staticmethod
    def _object_key(obj: dict[str, Any]) -> ObjectKey | None:
        metadata = obj.get("metadata") or {}
        kind, name = obj.get("kind"), metadata.get("name")
        if not kind or not name:
            return None
        return kind, metadata.get("namespace") or None, name

    @staticmethod
    def _entry_key(entry: injection_record.Entry) -> ObjectKey:
        return entry.object.kind, entry.object.namespace, entry.object.name

    @staticmethod
    def _reference_key(reference: KubernetesObject) -> ObjectKey:
        return reference.kind, reference.namespace, reference.name

    @staticmethod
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

    @staticmethod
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

    @staticmethod
    def _quote(text: str) -> str:
        return text.replace("\\", "\\\\").replace("'", "\\'")

    @staticmethod
    def _key_path(path: str, key: str) -> str:
        """Append a map key to a JSONPath, in the bracket form unless it is a plain identifier."""
        return f"{path}.{key}" if _PLAIN_KEY.match(key) else f"{path}['{ITBenchGroundTruthGenerator._quote(key)}']"

    @staticmethod
    def _item_path(path: str, name: str) -> str:
        """Append a list item that has a name to a JSONPath."""
        return f"{path}[?(@.name=='{ITBenchGroundTruthGenerator._quote(name)}')]"

    @staticmethod
    def _named(items: list[Any]) -> dict[str, Any] | None:
        """The items by name, or None when the list is not made of dicts with unique names."""
        named: dict[str, Any] = {}
        for item in items:
            name = item.get("name") if isinstance(item, dict) else None
            if not isinstance(name, str) or name in named:
                return None
            named[name] = item
        return named

    @staticmethod
    def _walk(before: Any, after: Any, path: str, changes: list[ground_truth.Change]) -> None:
        if isinstance(before, dict) and isinstance(after, dict):
            for key in sorted(before.keys() | after.keys()):
                ITBenchGroundTruthGenerator._walk_child(
                    before, after, key, ITBenchGroundTruthGenerator._key_path(path, key), changes
                )
        elif isinstance(before, list) and isinstance(after, list):
            old, new = ITBenchGroundTruthGenerator._named(before), ITBenchGroundTruthGenerator._named(after)
            if old is not None and new is not None:
                for name in [*old, *(name for name in new if name not in old)]:
                    ITBenchGroundTruthGenerator._walk_child(
                        old, new, name, ITBenchGroundTruthGenerator._item_path(path, name), changes
                    )
            elif len(before) == len(after):
                for index, (old_item, new_item) in enumerate(zip(before, after, strict=True)):
                    ITBenchGroundTruthGenerator._walk(old_item, new_item, f"{path}[{index}]", changes)
            else:
                changes.append(
                    ground_truth.Change(
                        path=path, operation=ground_truth.ChangeOperation.Changed, before=before, after=after
                    )
                )
        elif before != after:
            changes.append(
                ground_truth.Change(
                    path=path, operation=ground_truth.ChangeOperation.Changed, before=before, after=after
                )
            )

    @staticmethod
    def _walk_child(
        before: dict[str, Any], after: dict[str, Any], key: str, child: str, changes: list[ground_truth.Change]
    ) -> None:
        if key not in after:
            changes.append(
                ground_truth.Change(path=child, operation=ground_truth.ChangeOperation.Removed, before=before[key])
            )
        elif key not in before:
            changes.append(
                ground_truth.Change(path=child, operation=ground_truth.ChangeOperation.Added, after=after[key])
            )
        else:
            ITBenchGroundTruthGenerator._walk(before[key], after[key], child, changes)

    @staticmethod
    def _is_under(path: str, prefix: str) -> bool:
        return path == prefix or path.startswith((f"{prefix}.", f"{prefix}["))

    @staticmethod
    def _related(change: str, recorded: str) -> bool:
        """Whether a changed path and a recorded path name the same field, or one contains the other."""
        return ITBenchGroundTruthGenerator._is_under(change, recorded) or ITBenchGroundTruthGenerator._is_under(
            recorded, change
        )

    @staticmethod
    def _split(
        changes: list[ground_truth.Change], paths: list[str]
    ) -> tuple[list[ground_truth.Change], list[ground_truth.Change], list[str]]:
        """Split the changes into injected and observed, and list the recorded paths that no change matches."""
        if not paths:
            return changes, [], []
        related = ITBenchGroundTruthGenerator._related
        injected = [change for change in changes if any(related(change.path, path) for path in paths)]
        observed = [change for change in changes if change not in injected]
        unmatched = [path for path in paths if not any(related(change.path, path) for change in changes)]
        return injected, observed, unmatched

    @staticmethod
    def _latest(rows: list[TopologyRow], at: datetime) -> TopologyRow | None:
        found = None
        for row in rows:
            if row.time > at:
                break
            found = row
        return found

    @staticmethod
    def _manifest(obj: dict[str, Any]) -> dict[str, Any]:
        manifest = ITBenchGroundTruthGenerator._strip(obj)
        manifest.pop("status", None)
        metadata = manifest.get("metadata")
        if isinstance(metadata, dict):
            for key in ("creationTimestamp", "uid"):
                metadata.pop(key, None)
        return manifest

    @staticmethod
    def _restore_step(ref: KubernetesObject, changes: list[ground_truth.Change]) -> ground_truth.SolutionStep | None:
        """Invert the injected changes outside ``status``. Status follows from the spec, so it cannot be set back."""
        spec = [change for change in changes if not _STATUS_PATH.match(change.path)]
        fields = [
            ground_truth.GroundTruthField(path=change.path, value=change.before)
            for change in spec
            if change.operation != ground_truth.ChangeOperation.Added
        ]
        unset = [change.path for change in spec if change.operation == ground_truth.ChangeOperation.Added]
        if not fields and not unset:
            return None
        if ref.kind == "Secret":
            description = (
                f"Restore the data of the Secret {ref.name} to its value before the injection. "
                "The fields hold the recorded digests of those values, not the values."
            )
        else:
            description = (
                f"Set the changed fields of the {ref.kind} {ref.name} back to their values before the injection."
            )
        return ground_truth.SolutionStep(
            action=ground_truth.SolutionAction.Restore,
            description=description,
            object=ref,
            fields=fields,
            unset=unset,
        )

    @staticmethod
    def _solutions(
        fault_id: str, targets: list[KubernetesObject], steps: list[ground_truth.SolutionStep]
    ) -> list[ground_truth.Solution]:
        """The solutions of an injection. Only the restore strategy and the static data of class E exist."""
        if fault_id in _STATIC_SOLUTIONS:
            return [
                ground_truth.Solution(
                    id=solution_id,
                    rating=ground_truth.SolutionRating.Preferred,
                    steps=[
                        ground_truth.SolutionStep(
                            action=ground_truth.SolutionAction.Update, description=description, object=targets[0]
                        )
                    ],
                    strategy=ground_truth.SolutionStrategy.Static,
                )
                for solution_id, description in _STATIC_SOLUTIONS[fault_id]
                if targets
            ]
        if not steps:
            return []
        return [
            ground_truth.Solution(
                id="restore",
                rating=ground_truth.SolutionRating.Preferred,
                steps=steps,
                strategy=ground_truth.SolutionStrategy.Restore,
            )
        ]

    def _impacted(self, seeds: set[ObjectKey], excluded: set[ObjectKey]) -> dict[ObjectKey, KubernetesObject]:
        """The objects that share a component with a seed, found with the targets catalog of the applications.

        The injection record names resolved objects only, so the application is not known. A companion is an object
        of the same name and another kind that one catalog lists together with the seed, in the namespace of the seed,
        and that the topology holds. *excluded* are the objects that the records name.
        """
        found: dict[ObjectKey, KubernetesObject] = {}
        for seed in sorted(seeds, key=lambda key: (key[0], key[1] or "", key[2])):
            kind, namespace, name = seed
            if namespace is None or kind not in _COMPANION_KINDS:
                continue
            catalogs = [entry for entry in self._catalog.values() if entry.has_kubernetes_target(kind, name)]
            for companion in _COMPANION_KINDS:
                key = (companion, namespace, name)
                rows = self.topology.rows.get(key)
                if key in excluded or key in found or not rows:
                    continue
                if any(entry.has_kubernetes_target(companion, name) for entry in catalogs):
                    found[key] = KubernetesObject.model_validate(self._reference(rows[-1].object, key))
        return found

    @staticmethod
    def _reference(obj: dict[str, Any], key: ObjectKey) -> dict[str, Any]:
        kind, namespace, name = key
        return {"apiVersion": obj.get("apiVersion") or "v1", "kind": kind, "name": name, "namespace": namespace}

    @staticmethod
    def _is_owned(rows: list[TopologyRow]) -> bool:
        return any((row.object.get("metadata") or {}).get("ownerReferences") for row in rows)

    @cached_property
    def groups(self) -> list[injection_record.RecordedFault]:
        """The ``<group>-fault`` directories of the trial, ordered by group."""
        found = self._numbered(self._directory, _GROUP_DIRECTORY, directories=True)
        if not found:
            raise ITBenchGroundTruthGeneratorError(f"No injection records found in {self._directory}.")
        return [self._read_group(path, group) for group, path in found]

    @cached_property
    def topology(self) -> Topology:
        """The topology rows of the full dump that the recorder wrote, every row up to its end time."""
        path = self._directory / RECORDS_DIRECTORY / TOPOLOGY_FILE
        if not path.is_file():
            raise ITBenchGroundTruthGeneratorError(f"No topology file found at {path}.")

        csv.field_size_limit(2**30)
        rows: dict[ObjectKey, list[TopologyRow]] = defaultdict(list)
        newest: datetime | None = None
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for number, line in enumerate(csv.DictReader(handle, delimiter="\t"), start=2):
                try:
                    time = self.parse_timestamp(line["Timestamp"])
                    body = json.loads(line["Body"])
                    obj = body["object"]
                except (KeyError, TypeError, json.JSONDecodeError) as exc:
                    raise ITBenchGroundTruthGeneratorError(
                        f"Unreadable topology row {number} in {path}: {type(exc).__name__}."
                    ) from None
                key = self._object_key(obj)
                if key is None:
                    continue
                row_type = str(body.get("type", ""))
                rows[key].append(TopologyRow(time=time, type=row_type, object=self._redact_secret(obj)))
                newest = time if newest is None else max(newest, time)
        for key_rows in rows.values():
            key_rows.sort(key=lambda row: row.time)
        return Topology(newest_row_at=newest, rows=dict(rows))

    @cached_property
    def _named_objects(self) -> set[ObjectKey]:
        """The objects that the records name: entries of injections and waiters, and the targets of injections."""
        named: set[ObjectKey] = set()
        for group in self.groups:
            for injection in group.injections:
                named.update(self._entry_key(entry) for entry in injection.run.entries)
                named.update(
                    (target.kubernetes.kind, target.kubernetes.namespace, target.kubernetes.name)
                    for target in injection.metadata.targets
                )
            for waiter in group.waiters:
                named.update(self._entry_key(entry) for entry in waiter.run.entries)
        return named

    def scenario(self) -> ground_truth.ITBenchScenarioGroundTruth:
        """Derive the ground truth of the trial."""
        groups = self.groups
        topology = self.topology
        return ground_truth.ITBenchScenarioGroundTruth(
            injections=[self._derive_injection(injection, group) for group in groups for injection in group.injections],
            source=ground_truth.Source(newest_row_at=topology.newest_row_at),
        )

    def _read_run(self, directory: Path) -> injection_record.RecordedRun:
        started = self._read(directory / "0-status.json", injection_record.Status)
        end_path = directory / "1-status.json"
        ended = self._read(end_path, injection_record.Status) if end_path.is_file() else None
        return injection_record.RecordedRun(
            entries=[
                self._read(path, injection_record.Entry)
                for _, path in self._numbered(directory, _ENTRY_FILE, directories=False)
            ],
            ended=self._utc(ended.timestamp) if ended else None,
            started=self._utc(started.timestamp),
            status=ended.status if ended else started.status,
        )

    def _read_group(self, directory: Path, group: int) -> injection_record.RecordedFault:
        # A failed pre-injection waiter stops a group before the faults summary is written, so use the ones that exist.
        candidates = [
            directory / "summary.json",
            directory / injection_record.WaiterPhase.PreInjection.value / "summary.json",
            directory / injection_record.WaiterPhase.PostInjection.value / "summary.json",
        ]
        summaries = [path for path in candidates if path.is_file()]
        if not summaries:
            raise ITBenchGroundTruthGeneratorError(
                f"The injection record {directory} has no summary.json, so the end of the group is unknown."
            )
        injections = [
            injection_record.ITBenchScenarioInjectionRecord(
                metadata=self._read(path / "metadata.json", injection_record.Metadata), run=self._read_run(path)
            )
            for _, path in self._numbered(directory, _INDEXED_DIRECTORY, directories=True)
        ]
        waiters = []
        for phase in (injection_record.WaiterPhase.PreInjection, injection_record.WaiterPhase.PostInjection):
            phase_directory = directory / phase.value
            if phase_directory.is_dir():
                waiters += [
                    injection_record.RecordedWaiter(
                        metadata=self._read(path / "metadata.json", injection_record.WaiterMetadata),
                        run=self._read_run(path),
                    )
                    for _, path in self._numbered(phase_directory, _INDEXED_DIRECTORY, directories=True)
                ]
        ended = max(self._read(path, injection_record.Summary).ended for path in summaries)
        return injection_record.RecordedFault(ended=ended, group=group, injections=injections, waiters=waiters)

    def _faulted_object(
        self, entries: list[injection_record.Entry], rows: list[TopologyRow], start: datetime, end: datetime
    ) -> tuple[ground_truth.FaultedKubernetesObject, ground_truth.SolutionStep | None]:
        """Build the faulted object of all the entries that name it, and the step that undoes it."""
        ref = entries[0].object
        types = {entry.action.type for entry in entries}
        if ground_truth.ObjectAction.Created in types:
            action = ground_truth.ObjectAction.Created
        elif ground_truth.ObjectAction.Deleted in types:
            action = ground_truth.ObjectAction.Deleted
        else:
            action = ground_truth.ObjectAction.Modified
        paths = list(dict.fromkeys(path for entry in entries for path in entry.action.paths))
        root_cause = any(entry.root_cause for entry in entries)

        before, after = self._latest(rows, start), self._latest(rows, end)
        changes: list[ground_truth.Change] = []
        observed: list[ground_truth.Change] = []
        unmatched: list[str] = []
        step: ground_truth.SolutionStep | None = None
        if action == ground_truth.ObjectAction.Modified:
            diff = []
            if before and after and "DELETED" not in (before.type, after.type):
                diff = self.diff_objects(before.object, after.object)
            changes, observed, unmatched = self._split(diff, paths)
            step = self._restore_step(ref, changes)
        elif action == ground_truth.ObjectAction.Deleted:
            deleted = [row for row in rows if start < row.time <= end and row.type == "DELETED"]
            last = deleted[-1] if deleted else before
            if last:
                changes = [ground_truth.Change(path="$", operation=ground_truth.ChangeOperation.Removed)]
                step = ground_truth.SolutionStep(
                    action=ground_truth.SolutionAction.Recreate,
                    description=f"Create the {ref.kind} {ref.name} again from its last recorded state.",
                    object=ref,
                    manifest=self._manifest(last.object),
                )
        else:
            step = ground_truth.SolutionStep(
                action=ground_truth.SolutionAction.Update,
                description=f"Correct the {ref.kind} {ref.name} so that it no longer causes the fault.",
                object=ref,
            )
        faulted = ground_truth.FaultedKubernetesObject(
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

    def _derive_injection(
        self, injection: injection_record.ITBenchScenarioInjectionRecord, group: injection_record.RecordedFault
    ) -> ground_truth.Injection:
        topology = self.topology
        named = self._named_objects
        fault = ground_truth.Fault(
            group=injection.metadata.fault.group, id=injection.metadata.fault.id, index=injection.metadata.fault.index
        )
        library_entry = self._faults.get(fault.id)
        signals = library_entry.signals if library_entry else Signals()
        run = injection.run
        if run.status != injection_record.StatusType.Completed:
            return ground_truth.Injection(
                ended=run.ended, fault=fault, finished=False, signals=signals, started=run.started
            )

        start, end = run.started, group.ended
        grouped: dict[ObjectKey, list[injection_record.Entry]] = defaultdict(list)
        for entry in run.entries:
            grouped[self._entry_key(entry)].append(entry)
        faulted: list[ground_truth.FaultedKubernetesObject] = []
        steps: list[ground_truth.SolutionStep] = []
        for key, entries in grouped.items():
            obj, step = self._faulted_object(entries, topology.rows.get(key, []), start, end)
            faulted.append(obj)
            if step:
                steps.append(step)
        targets = [target.kubernetes for target in injection.metadata.targets]
        impacted = self._impacted({*grouped, *(self._reference_key(target) for target in targets)}, named)

        waited: dict[ObjectKey, KubernetesObject] = {}
        for waiter in group.waiters:
            for entry in waiter.run.entries:
                if self._entry_key(entry) not in grouped:
                    waited.setdefault(self._entry_key(entry), entry.object)

        namespaces = {
            item.namespace
            for item in (*(entry.object for entry in run.entries), *targets, *waited.values())
            if item.namespace
        }
        unchanged: list[ground_truth.UnchangedKubernetesObject] = []
        deployed: list[KubernetesObject] = []
        for key, rows in sorted(topology.rows.items(), key=lambda item: (item[0][0], item[0][1] or "", item[0][2])):
            if key[1] not in namespaces or key in named or key in impacted or key[0] == "Event" or self._is_owned(rows):
                continue
            before, after = self._latest(rows, start), self._latest(rows, end)
            if before is None:
                first = rows[0]
                if first.type == "ADDED" and start < first.time <= end:
                    deployed.append(KubernetesObject.model_validate(self._reference(first.object, key)))
                continue
            if before.type == "DELETED" or after is None:
                continue
            if after.type == "DELETED":
                changes = [ground_truth.Change(path="$", operation=ground_truth.ChangeOperation.Removed)]
            else:
                changes = self.diff_objects(before.object, after.object, skip_status=True)
            unchanged.append(
                ground_truth.UnchangedKubernetesObject.model_validate(
                    {**self._reference(after.object, key), "changes": changes}
                )
            )

        return ground_truth.Injection(
            ended=run.ended,
            entities=ground_truth.Entities(
                faulted=ground_truth.FaultedEntityGroup(kubernetes=faulted),
                impacted=ground_truth.EntityGroup(kubernetes=list(impacted.values())),
                deployed=ground_truth.EntityGroup(kubernetes=deployed),
                unchanged=ground_truth.UnchangedEntityGroup(kubernetes=unchanged),
                waited=ground_truth.EntityGroup(kubernetes=list(waited.values())),
            ),
            fault=fault,
            finished=True,
            signals=signals,
            solutions=self._solutions(fault.id, targets, steps),
            started=run.started,
        )
