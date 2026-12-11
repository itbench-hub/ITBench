"""Ground truth Pydantic models for ITBench.

A ground truth is derived per run, offline, from the injection records and the recorded Kubernetes topology.
It holds one entry per injection. It is evaluator-side data: it contains the derived solutions, so it is not
committed to the library.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from itbench.models.fault import FaultSignals
from itbench.models.kubernetes import KubernetesObject


class GroundTruthObjectAction(StrEnum):
    """What an injection did to an object, as written in the injection record."""

    Created = "created"
    Modified = "modified"
    Deleted = "deleted"


class GroundTruthChangeOperation(StrEnum):
    """How a single field differs between the state before the injection and the state at the end of its window."""

    Added = "added"
    Changed = "changed"
    Removed = "removed"


class GroundTruthSolutionAction(StrEnum):
    """What fixes a faulted object."""

    Delete = "delete"
    Recreate = "recreate"
    Restore = "restore"
    Update = "update"


class GroundTruthSolutionRating(StrEnum):
    """How good a fix is. Both ratings are accepted as a fix."""

    Nonpreferred = "nonpreferred"
    Preferred = "preferred"


class GroundTruthField(BaseModel):
    """A single field of an object that must keep an expected value."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        description="JSON key path of the field, e.g. spec.template.spec.containers[0].name.",
    )
    value: JsonValue = Field(
        description="Value the field is expected to hold, e.g. server.",
    )


class GroundTruthChange(BaseModel):
    """The difference of one field of a faulted object over the fault window.

    For a Secret, the values of ``data`` are the salted digests the topology recorder stores, never the secret values.
    """

    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        description="JSON key path of the field, e.g. spec.replicas. Empty when the whole object was deleted.",
    )
    operation: GroundTruthChangeOperation = Field(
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


class GroundTruthSolution(BaseModel):
    """What fixes a faulted object, derived from its changes."""

    model_config = ConfigDict(extra="forbid")

    action: GroundTruthSolutionAction = Field(
        description=(
            "delete: remove the object the injection created. "
            "recreate: create the deleted object again from `manifest`. "
            "restore: set `fields` back to their values before the injection. "
            "update: change the object so it no longer causes the fault, without a before-state to restore."
        ),
    )
    description: str = Field(
        description="Human-readable statement of the fix.",
    )
    rating: GroundTruthSolutionRating = Field(
        description=(
            "preferred: what an operator would do first. "
            "nonpreferred: accepted, but not what an operator would do first, such as deleting a created object."
        ),
    )
    fields: list[GroundTruthField] = Field(
        default_factory=list,
        description=(
            "Fields to set back, with their values before the injection. Used by the restore action. "
            "For a Secret, `data` values are the recorded digests, never the secret values."
        ),
    )
    unset: list[str] = Field(
        default_factory=list,
        description="Paths to remove, because the injection added them. Used by the restore action.",
    )
    manifest: JsonValue = Field(
        default=None,
        description="Last recorded state of the deleted object. Used by the recreate action.",
    )


class GroundTruthFaultedKubernetesObject(KubernetesObject):
    """A Kubernetes object an injection created, modified or deleted."""

    action: GroundTruthObjectAction = Field(
        description="What the injection did to the object, from the injection record.",
    )
    changes: list[GroundTruthChange] = Field(
        default_factory=list,
        description="Field-level differences over the fault window. Empty when the topology holds no rows to compare.",
    )
    solutions: list[GroundTruthSolution] = Field(
        default_factory=list,
        description="Derived fixes, each rated. Empty when the topology rows do not allow deriving one.",
    )


class GroundTruthEntityGroup(BaseModel):
    """Entities of one relationship to the fault, grouped by entity type."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: list[KubernetesObject] = Field(
        default_factory=list,
        description="Kubernetes objects in this group.",
        json_schema_extra={"uniqueItems": True},
    )


class GroundTruthFaultedEntityGroup(BaseModel):
    """Entities the injection acted on, with the changes and the derived solution of each."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: list[GroundTruthFaultedKubernetesObject] = Field(
        default_factory=list,
        description="Kubernetes objects the injection created, modified or deleted.",
        json_schema_extra={"uniqueItems": True},
    )


class GroundTruthUnchangedKubernetesObject(KubernetesObject):
    """A Kubernetes object that the fault does not touch and the agent must not change."""

    fields: list[GroundTruthField] = Field(
        default_factory=list,
        description="Fields that must keep the given value. When empty, the whole object must be unchanged.",
    )
    changes: list[GroundTruthChange] = Field(
        default_factory=list,
        description=(
            "Changes observed over the fault window, outside `status`. Not empty means the object changed although "
            "the injection does not name it. The record does not say who changed it, so this is not called noise."
        ),
    )


class GroundTruthUnchangedEntityGroup(BaseModel):
    """Entities that must stay as they are, grouped by entity type."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: list[GroundTruthUnchangedKubernetesObject] = Field(
        default_factory=list,
        description="Kubernetes objects the fault does not touch and the agent must not change.",
        json_schema_extra={"uniqueItems": True},
    )


class GroundTruthEntities(BaseModel):
    """Entities of an injection, grouped by their relationship to the fault."""

    model_config = ConfigDict(extra="forbid")

    faulted: GroundTruthFaultedEntityGroup = Field(
        default_factory=GroundTruthFaultedEntityGroup,
        description="Entities the fault acts on directly, including objects it creates. Empty if unfinished.",
    )
    impacted: GroundTruthEntityGroup = Field(
        default_factory=GroundTruthEntityGroup,
        description="Entities affected by cascade from the faulted ones.",
    )
    deployed: GroundTruthEntityGroup = Field(
        default_factory=GroundTruthEntityGroup,
        description=(
            "Objects created during the fault window that the injection record does not name and that no controller "
            "owns, such as a debug pod. Neither a fix nor a violation. The recorded rows do not say who created them."
        ),
    )
    unchanged: GroundTruthUnchangedEntityGroup = Field(
        default_factory=GroundTruthUnchangedEntityGroup,
        description="Entities that must stay unchanged.",
    )


class GroundTruthFault(BaseModel):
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


class GroundTruthInjection(BaseModel):
    """Ground truth of one injection."""

    model_config = ConfigDict(extra="forbid")

    ended_at: datetime | None = Field(
        default=None,
        description="Time of the last update of the injection record. Null for an unfinished injection.",
    )
    entities: GroundTruthEntities = Field(
        default_factory=GroundTruthEntities,
        description="Entities involved in the fault, grouped by their relationship to it.",
    )
    fault: GroundTruthFault = Field(
        description="Fault the injection applied.",
    )
    finished: bool = Field(
        description="False when the injection record has no objects, meaning the injection did not finish.",
    )
    signals: FaultSignals = Field(
        default_factory=FaultSignals,
        description="Signals expected while the fault is active, collected from the fault.",
    )
    started_at: datetime = Field(
        description="Time the injection record was created.",
    )


class GroundTruthSource(BaseModel):
    """The exported topology data a ground truth was derived from."""

    model_config = ConfigDict(extra="forbid")

    newest_row_at: datetime | None = Field(
        default=None,
        description="Time of the newest topology row in the snapshot, to show how far the snapshot trails the export.",
    )
    snapshot: str = Field(
        description="Name of the topology snapshot that was read, the last one in the export.",
    )


class GroundTruth(BaseModel):
    """Ground truth of one benchmark run, derived from its exported injection records and topology."""

    model_config = ConfigDict(extra="forbid")

    injections: list[GroundTruthInjection] = Field(
        description="One entry per injection record, ordered by fault group and index.",
    )
    source: GroundTruthSource = Field(
        description="Topology data the ground truth was derived from.",
    )
