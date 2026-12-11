"""Injection record Pydantic model for ITBench.

The record is written by ``project/roles/faults/tasks/record_injection.yaml`` and exported by the recorders role.
It holds names and timing only, never values.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from itbench.models.ground_truth import GroundTruthFault, GroundTruthObjectAction
from itbench.models.kubernetes import KubernetesObject


class InjectionRecordObject(KubernetesObject):
    """An object an injection created, modified or deleted."""

    action: GroundTruthObjectAction = Field(
        description="What the injection did to the object.",
    )


class InjectionRecord(BaseModel):
    """The record of one injection."""

    model_config = ConfigDict(extra="forbid")

    created_at: datetime = Field(
        alias="createdAt",
        description="Time the injection started.",
    )
    fault: GroundTruthFault = Field(
        description="Fault the injection applied.",
    )
    objects: list[InjectionRecordObject] = Field(
        default_factory=list,
        description="Objects the injection touched. Missing for an injection that did not finish.",
    )
    targets: list[KubernetesObject] = Field(
        default_factory=list,
        description="Objects the scenario named as targets.",
    )
    updated_at: list[datetime] = Field(
        default_factory=list,
        alias="updatedAt",
        description="One time per update of the record. The last one is the end of the injection.",
    )
