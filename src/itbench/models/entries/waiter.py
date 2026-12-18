"""Waiter Pydantic models for ITBench engine primitives."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.kubernetes import KubernetesWorkload


class ITBenchWaiter(BaseModel):
    """Shared base for all waiter catalog entries."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(
        default=None,
        description="Description of what the waiter does.",
    )
    id: str = Field(
        description="Unique slug identifier for the waiter.",
    )
    name: str | None = Field(
        default=None,
        description="Human-readable name of the waiter.",
    )
    platforms: list[ITBenchPlatform] = Field(
        default_factory=list,
        description="Target platforms this waiter applies to.",
        json_schema_extra={"uniqueItems": True},
    )


class WaiterDeleteWorkloadPods(ITBenchWaiter):
    """Waiter that deletes all pods associated with a Kubernetes workload."""

    id: Literal["delete-workload-pods"] = Field(
        default="delete-workload-pods",
        description="Unique slug identifier for the waiter.",
        frozen=True,
    )
    platforms: list[ITBenchPlatform] = Field(
        default=[ITBenchPlatform.Kubernetes, ITBenchPlatform.OpenShift],
        description="Target platforms this waiter applies to.",
        frozen=True,
        json_schema_extra={"uniqueItems": True},
    )
    workload: KubernetesWorkload = Field(
        description="Target workload whose pods will be deleted.",
    )


class WaiterPauseExecution(ITBenchWaiter):
    """Waiter that pauses execution for a fixed number of seconds."""

    id: Literal["pause-execution"] = Field(
        default="pause-execution",
        description="Unique slug identifier for the waiter.",
        frozen=True,
    )
    platforms: list[ITBenchPlatform] = Field(
        default=[ITBenchPlatform.Localhost],
        description="Target platforms this waiter applies to.",
        frozen=True,
        json_schema_extra={"uniqueItems": True},
    )
    seconds: int = Field(
        default=30,
        description="Number of seconds to pause execution.",
        gt=0,
    )


class WaiterRestartKubernetesWorkload(ITBenchWaiter):
    """Waiter that restarts a Kubernetes workload and waits for it to become ready."""

    id: Literal["restart-kubernetes-workload"] = Field(
        default="restart-kubernetes-workload",
        description="Unique slug identifier for the waiter.",
        frozen=True,
    )
    platforms: list[ITBenchPlatform] = Field(
        default=[ITBenchPlatform.Kubernetes, ITBenchPlatform.OpenShift],
        description="Target platforms this waiter applies to.",
        frozen=True,
        json_schema_extra={"uniqueItems": True},
    )
    workload: KubernetesWorkload = Field(
        description="Target workload to restart.",
    )


class WaiterScaleKubernetesWorkload(ITBenchWaiter):
    """Waiter that scales a Kubernetes workload to a desired replica count."""

    id: Literal["scale-kubernetes-workload"] = Field(
        default="scale-kubernetes-workload",
        description="Unique slug identifier for the waiter.",
        frozen=True,
    )
    platforms: list[ITBenchPlatform] = Field(
        default=[ITBenchPlatform.Kubernetes, ITBenchPlatform.OpenShift],
        description="Target platforms this waiter applies to.",
        frozen=True,
        json_schema_extra={"uniqueItems": True},
    )
    replicas: int = Field(
        default=1,
        description="Desired number of replicas to scale the workload to.",
        gt=0,
    )
    workload: KubernetesWorkload = Field(
        description="Target workload to scale.",
    )


class WaiterUnassignWorkloadContainerResourceLimits(ITBenchWaiter):
    """Waiter that removes the resource limits of a container in a Kubernetes workload."""

    id: Literal["unassign-workload-container-resource-limits"] = Field(
        default="unassign-workload-container-resource-limits",
        description="Unique slug identifier for the waiter.",
        frozen=True,
    )
    platforms: list[ITBenchPlatform] = Field(
        default=[ITBenchPlatform.Kubernetes, ITBenchPlatform.OpenShift],
        description="Target platforms this waiter applies to.",
        frozen=True,
        json_schema_extra={"uniqueItems": True},
    )
    container: str = Field(
        description="Name of the container whose resource limits will be removed.",
    )
    workload: KubernetesWorkload = Field(
        description="Target workload containing the container.",
    )


ITBenchWaiters = Annotated[
    WaiterDeleteWorkloadPods
    | WaiterPauseExecution
    | WaiterRestartKubernetesWorkload
    | WaiterScaleKubernetesWorkload
    | WaiterUnassignWorkloadContainerResourceLimits,
    Field(discriminator="id"),
]
