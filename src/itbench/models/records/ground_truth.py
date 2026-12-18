"""Ground truth Pydantic models for ITBench.

A ground truth is derived per run, offline, from the injection records and the recorded Kubernetes topology.
It holds one entry per injection. It is evaluator-side data: it contains the derived solutions, so it is not
committed to the library.

Every ``path`` is a JSONPath that starts with ``$``. A list item that has a ``name`` is addressed by it,
``$.spec.template.spec.containers[?(@.name=='checkout')].image``, and any other list item by its index. A key that is
not a plain identifier uses the bracket form, ``$.metadata.annotations['deployment.kubernetes.io/revision']``.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from itbench.models.entries.domain import ITBenchDomain
from itbench.models.entries.fault import Signals
from itbench.models.kubernetes import KubernetesObject


class ObjectAction(StrEnum):
    """What an injection did to an object, as written in the injection record."""

    Created = "created"
    Modified = "modified"
    Deleted = "deleted"


class ChangeOperation(StrEnum):
    """How a single field differs between the state before the injection and the state at the end of its window."""

    Added = "added"
    Changed = "changed"
    Removed = "removed"


class SolutionAction(StrEnum):
    """What one step of a solution does to an object."""

    Delete = "delete"
    Recreate = "recreate"
    Restore = "restore"
    Update = "update"


class SolutionStrategy(StrEnum):
    """How a solution was derived."""

    Restore = "restore"
    Static = "static"


class SolutionRating(StrEnum):
    """How good a fix is. Both ratings are accepted as a fix."""

    Nonpreferred = "nonpreferred"
    Preferred = "preferred"


class GroundTruthField(BaseModel):
    """A single field of an object that must keep an expected value."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        description="JSONPath of the field, e.g. $.spec.template.spec.containers[?(@.name=='server')].name.",
    )
    value: JsonValue = Field(
        description="Value the field is expected to hold, e.g. server.",
    )


class Change(BaseModel):
    """The difference of one field of an object over the fault window.

    For a Secret, the values of ``data`` are the salted digests the topology recorder stores, never the secret values.
    """

    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        description="JSONPath of the field, e.g. $.spec.replicas. $ when the whole object was deleted.",
    )
    operation: ChangeOperation = Field(
        description="Whether the field was added, changed or removed.",
    )
    before: JsonValue = Field(
        default=None,
        description="Value before the injection. Null when the field was added.",
    )
    after: JsonValue = Field(
        default=None,
        description="Value at the end of the fault window. Null when the field was removed.",
    )


class SolutionStep(BaseModel):
    """One step of a solution: what to do to one object."""

    model_config = ConfigDict(extra="forbid")

    action: SolutionAction = Field(
        description=(
            "delete: remove the object. "
            "recreate: create the deleted object again from `manifest`. "
            "restore: set `fields` back to their values before the injection and remove the paths in `unset`. "
            "update: change the object so it no longer causes the fault, without a before-state to restore."
        ),
    )
    description: str = Field(
        description="Human-readable statement of the step.",
    )
    object: KubernetesObject = Field(
        description="Object the step acts on.",
    )
    fields: list[GroundTruthField] = Field(
        default_factory=list,
        description=(
            "Fields to set back, with their values before the injection. Used by the restore action. "
            "For a Secret, `data` values are the recorded digests, never the secret values."
        ),
    )
    manifest: JsonValue = Field(
        default=None,
        description="Last recorded state of the deleted object. Used by the recreate action.",
    )
    unset: list[str] = Field(
        default_factory=list,
        description="JSONPaths to remove, because the injection added them. Used by the restore action.",
    )


class Solution(BaseModel):
    """One way to fix an injection. Several solutions of an injection are alternatives."""

    model_config = ConfigDict(extra="forbid")

    domains: list[ITBenchDomain] = Field(
        default_factory=list,
        description="Domains the solution is accepted in. Empty means any domain.",
        json_schema_extra={"uniqueItems": True},
    )
    id: str = Field(
        description="Identifier of the solution within the injection.",
    )
    rating: SolutionRating = Field(
        description=(
            "preferred: what an operator would do first. "
            "nonpreferred: accepted, but not what an operator would do first, such as deleting a created object."
        ),
    )
    steps: list[SolutionStep] = Field(
        description="Steps in the order they are done. A solution is complete when all of them are done.",
    )
    strategy: SolutionStrategy = Field(
        description=(
            "restore: the solution undoes the injected changes of the objects that cause the fault. "
            "static: the solution is evaluator-side data, for a fault whose state lives outside Kubernetes objects."
        ),
    )


class FaultedKubernetesObject(KubernetesObject):
    """A Kubernetes object an injection created, modified or deleted."""

    action: ObjectAction = Field(
        description="What the injection did to the object, from the injection record.",
    )
    changes: list[Change] = Field(
        default_factory=list,
        description=(
            "Injected changes: the field-level differences over the fault window that the recorded `paths` name. "
            "Empty when the topology holds no rows to compare, or when the injection undid itself."
        ),
    )
    observed_changes: list[Change] = Field(
        default_factory=list,
        description=(
            "Differences over the fault window that the recorded `paths` do not name, such as `status` and the "
            "defaults a controller sets."
        ),
    )
    paths: list[str] = Field(
        default_factory=list,
        description="JSONPaths the injection record names for the object, in the order they were written.",
    )
    root_cause: bool = Field(
        description="Whether the object is part of the root cause. False for an object the injection only touched.",
    )
    unmatched_paths: list[str] = Field(
        default_factory=list,
        description=(
            "Recorded `paths` that no difference over the fault window matches, because the injection undid itself "
            "or the path drifted from the task that wrote it."
        ),
    )


class EntityGroup(BaseModel):
    """Entities of one relationship to the fault, grouped by entity type."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: list[KubernetesObject] = Field(
        default_factory=list,
        description="Kubernetes objects in this group.",
        json_schema_extra={"uniqueItems": True},
    )


class FaultedEntityGroup(BaseModel):
    """Entities the injection acted on, with the changes of each."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: list[FaultedKubernetesObject] = Field(
        default_factory=list,
        description="Kubernetes objects the injection created, modified or deleted.",
        json_schema_extra={"uniqueItems": True},
    )


class UnchangedKubernetesObject(KubernetesObject):
    """A Kubernetes object that the fault does not touch and the agent must not change."""

    fields: list[GroundTruthField] = Field(
        default_factory=list,
        description="Fields that must keep the given value. When empty, the whole object must be unchanged.",
    )
    changes: list[Change] = Field(
        default_factory=list,
        description=(
            "Changes observed over the fault window, outside `status`. Not empty means the object changed although "
            "the injection does not name it. The record does not say who changed it, so this is not called noise."
        ),
    )


class UnchangedEntityGroup(BaseModel):
    """Entities that must stay as they are, grouped by entity type."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: list[UnchangedKubernetesObject] = Field(
        default_factory=list,
        description="Kubernetes objects the fault does not touch and the agent must not change.",
        json_schema_extra={"uniqueItems": True},
    )


class Entities(BaseModel):
    """Entities of an injection, grouped by their relationship to the fault."""

    model_config = ConfigDict(extra="forbid")

    faulted: FaultedEntityGroup = Field(
        default_factory=FaultedEntityGroup,
        description="Entities the fault acts on directly, including objects it creates. Empty if unfinished.",
    )
    impacted: EntityGroup = Field(
        default_factory=EntityGroup,
        description="Entities affected by cascade from the faulted ones.",
    )
    deployed: EntityGroup = Field(
        default_factory=EntityGroup,
        description=(
            "Objects created during the fault window that the injection record does not name and that no controller "
            "owns, such as a debug pod. Neither a fix nor a violation. The recorded rows do not say who created them."
        ),
    )
    unchanged: UnchangedEntityGroup = Field(
        default_factory=UnchangedEntityGroup,
        description="Entities that must stay unchanged.",
    )
    waited: EntityGroup = Field(
        default_factory=EntityGroup,
        description=(
            "Objects the waiters of the fault group acted on, such as a workload that is scaled down and up again. "
            "Neither a fix nor a violation, so they are not listed under `unchanged`."
        ),
    )


class Fault(BaseModel):
    """The fault an injection applied, as written in the injection record."""

    model_config = ConfigDict(extra="forbid")

    group: int = Field(
        description="Position of the fault group the injection ran in.",
    )
    id: str = Field(
        description="Fault identifier, e.g. scaled-to-zero-kubernetes-workload.",
    )
    index: int = Field(
        description="Position of the fault in its group.",
    )


class Injection(BaseModel):
    """Ground truth of one injection."""

    model_config = ConfigDict(extra="forbid")

    ended: datetime | None = Field(
        default=None,
        description="Time the injection ended. Null when the injection has no end status, because it was stopped.",
    )
    entities: Entities = Field(
        default_factory=Entities,
        description="Entities involved in the fault, grouped by their relationship to it.",
    )
    fault: Fault = Field(
        description="Fault the injection applied.",
    )
    finished: bool = Field(
        description="False when the injection did not complete, so its record may be missing entries.",
    )
    signals: Signals = Field(
        default_factory=Signals,
        description="Signals expected while the fault is active, collected from the fault.",
    )
    solutions: list[Solution] = Field(
        default_factory=list,
        description="Alternative ways to fix the injection. Empty when the records do not allow deriving one.",
    )
    started: datetime = Field(
        description="Time the injection started.",
    )


class Source(BaseModel):
    """The exported topology data a ground truth was derived from."""

    model_config = ConfigDict(extra="forbid")

    newest_row_at: datetime | None = Field(
        default=None,
        description="Time of the newest topology row in the snapshot, to show how far the snapshot trails the export.",
    )
    snapshot: str = Field(
        description="Name of the topology snapshot that was read, the last one in the export.",
    )


class ITBenchScenarioGroundTruth(BaseModel):
    """Ground truth of one benchmark run, derived from its injection records and exported topology."""

    model_config = ConfigDict(extra="forbid")

    injections: list[Injection] = Field(
        description="One entry per injection record, ordered by fault group and index.",
    )
    source: Source = Field(
        description="Topology data the ground truth was derived from.",
    )

    @property
    def unfinished_injections(self) -> int:
        """How many injections did not complete."""
        return sum(1 for injection in self.injections if not injection.finished)
