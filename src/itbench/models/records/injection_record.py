"""Injection record models for ITBench.

Each Pydantic model is a direct translation of one JSON file that ``itbench inject faults`` or the playbooks it runs
(``execute_injection.yaml``, ``execute_waiter.yaml``) write on the machine that runs the command, under
``<local storage>/<group>-fault/``. The models do not know where a file sits or
how files belong together: finding and merging them is done by ``itbench.ground_truth``, which holds the files of one
directory together in the dataclasses at the end. A record holds names, paths and times only, never values.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from itbench.models.kubernetes import KubernetesObject
from itbench.models.records.ground_truth import ObjectAction


class StatusType(StrEnum):
    """Status an injection or a waiter writes."""

    Completed = "completed"
    Failed = "failed"
    Started = "started"


class WaiterPhase(StrEnum):
    """Phase of a fault group a waiter runs in."""

    PostInjection = "post-injection"
    PreInjection = "pre-injection"


class Status(BaseModel):
    """``0-status.json`` (status ``started``) and ``1-status.json`` (``completed`` or ``failed``)."""

    model_config = ConfigDict(extra="forbid")

    status: StatusType = Field(
        description="Status the file records.",
    )
    timestamp: datetime = Field(
        description="Time the status was written, in UTC.",
    )


class Action(BaseModel):
    """What a task did to an object."""

    model_config = ConfigDict(extra="forbid")

    completed: datetime = Field(
        description="Time the action completed, in UTC.",
    )
    paths: list[str] = Field(
        default_factory=list,
        description="JSONPath of every field the action changed. Only for a modified object, and never with values.",
    )
    type: ObjectAction = Field(
        description="What the action did to the object.",
    )


class Entry(BaseModel):
    """``<n>-entry.json``: one action of an injection or a waiter."""

    model_config = ConfigDict(extra="forbid")

    action: Action = Field(
        description="What was done to the object.",
    )
    object: KubernetesObject = Field(
        description="Object the action was done to.",
    )
    root_cause: bool = Field(
        description="Whether the object is part of the root cause of the fault. Always false for a waiter.",
    )


class Fault(BaseModel):
    """The fault an injection applied."""

    model_config = ConfigDict(extra="forbid")

    group: int = Field(
        description="Position of the fault group in its scenario.",
    )
    id: str = Field(
        description="Fault identifier, e.g. scaled-to-zero-kubernetes-workload.",
    )
    index: int = Field(
        description="Position of the fault in its group.",
    )


class Waiter(BaseModel):
    """The waiter a task ran."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        description="Waiter identifier, e.g. scale-kubernetes-workload.",
    )
    index: int = Field(
        description="Position of the waiter in its phase.",
    )
    phase: WaiterPhase = Field(
        description="Phase of the fault group the waiter ran in.",
    )


class Target(BaseModel):
    """A target of an injection, as the scenario names it."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: KubernetesObject = Field(
        description="Kubernetes object the scenario targets.",
    )


class Metadata(BaseModel):
    """``metadata.json`` of an injection."""

    model_config = ConfigDict(extra="forbid")

    fault: Fault = Field(
        description="Fault the injection applied.",
    )
    targets: list[Target] = Field(
        default_factory=list,
        description="Targets the scenario names for the injection.",
    )


class WaiterMetadata(BaseModel):
    """``metadata.json`` of a waiter."""

    model_config = ConfigDict(extra="forbid")

    waiter: Waiter = Field(
        description="Waiter the task ran.",
    )


class RandomSeed(BaseModel):
    """Random seed of the fault group."""

    model_config = ConfigDict(extra="forbid")

    seed: int | str | None = Field(
        default=None,
        description="Random seed used for the injections.",
    )


class InjectionsSummaryData(BaseModel):
    """Injections data in the group summary."""

    model_config = ConfigDict(extra="forbid")

    count: int = Field(
        description="Number of injections in the group.",
    )
    random: RandomSeed = Field(
        default_factory=RandomSeed,
        description="Random seed information.",
    )


class InjectionsSummary(BaseModel):
    """``summary.json`` of the fault group."""

    model_config = ConfigDict(extra="forbid")

    ended: datetime = Field(
        description="Time the group ended, also when it failed, in UTC.",
    )
    injections: InjectionsSummaryData = Field(
        description="Injections count and random seed.",
    )
    started: datetime = Field(
        description="Time the group started, in UTC.",
    )


class Summary(BaseModel):
    """``summary.json`` of the injections of a group, and of the waiters of a phase.

    Only the times are read. The other keys differ between the two files (injection count and random seed, or waiter
    count), so they are ignored.
    """

    model_config = ConfigDict(extra="ignore")

    ended: datetime = Field(
        description="Time the role ended, also when it failed, in UTC.",
    )
    started: datetime = Field(
        description="Time the role started, in UTC.",
    )


@dataclass(frozen=True)
class RecordedRun:
    """What the files of one injection or waiter directory say, merged."""

    entries: list[Entry]
    ended: datetime | None
    started: datetime
    status: StatusType


@dataclass(frozen=True)
class ITBenchScenarioInjectionRecord:
    """One ``<index>-<fault id>/`` directory: its ``metadata.json`` and its merged run."""

    metadata: Metadata
    run: RecordedRun


@dataclass(frozen=True)
class RecordedWaiter:
    """One ``<index>-<waiter id>/`` directory of a phase."""

    metadata: WaiterMetadata
    run: RecordedRun


@dataclass(frozen=True)
class RecordedFault:
    """One ``<group>-fault/`` directory. It ends when the last of its summaries ended."""

    ended: datetime
    group: int
    injections: list[ITBenchScenarioInjectionRecord]
    waiters: list[RecordedWaiter]
