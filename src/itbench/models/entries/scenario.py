"""Scenario Pydantic models for ITBench."""

from pydantic import BaseModel, ConfigDict, Field

from itbench.models.entries.domain import ITBenchDomain
from itbench.models.entries.waiter import ITBenchWaiters
from itbench.models.kubernetes import KubernetesObjects


class FaultTarget(BaseModel):
    """A concrete Kubernetes object target for a scenario fault injection."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: KubernetesObjects = Field(
        description="The Kubernetes object to target for this injection.",
    )


class FaultWaiters(BaseModel):
    """Pre- and post-injection waiter steps for a fault block."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    post_injection: list[ITBenchWaiters] = Field(
        default_factory=list,
        alias="postInjection",
        description="Waiters to run after fault injection.",
    )
    pre_injection: list[ITBenchWaiters] = Field(
        default_factory=list,
        alias="preInjection",
        description="Waiters to run before fault injection.",
    )


class FaultInjection(BaseModel):
    """A single fault injection within a fault block."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        description="Fault slug identifier.",
    )
    targets: list[FaultTarget] = Field(
        default_factory=list,
        description=(
            "Runtime targets for this injection. "
            "Overrides the template targets defined in the fault catalog entry. "
            "Leave empty only for targetless faults."
        ),
        json_schema_extra={"uniqueItems": True},
    )


class Fault(BaseModel):
    """A group of fault injections with optional waiters."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    injections: list[FaultInjection] = Field(
        description="One or more fault injections to apply together.",
    )
    wait_for: FaultWaiters | None = Field(
        default=None,
        alias="waitFor",
        description="Waiter steps to run before or after this fault block.",
    )


class Application(BaseModel):
    """An application enablement entry in a scenario."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=True,
        description="Whether this application is enabled for the scenario.",
    )
    id: str = Field(
        description="Application slug identifier.",
    )


class Environment(BaseModel):
    """Environment definition for a scenario."""

    model_config = ConfigDict(extra="forbid")

    applications: list[Application] = Field(
        default_factory=list,
        description="List of applications configured for the scenario.",
        json_schema_extra={"uniqueItems": True},
    )
    domains: list[ITBenchDomain] = Field(
        default_factory=list,
        description="List of domains enabled for the scenario.",
        json_schema_extra={"uniqueItems": True},
    )


class ITBenchLibraryScenarioEntry(BaseModel):
    """A complete benchmark scenario definition."""

    model_config = ConfigDict(extra="forbid")

    environment: Environment = Field(
        description="Environment configuration for the scenario.",
    )
    faults: list[Fault] = Field(
        description="Ordered list of fault blocks to inject.",
    )
