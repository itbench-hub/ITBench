"""Scenario Pydantic models for ITBench."""

from pydantic import BaseModel, ConfigDict, Field

from itbench.models.entries.application import ITBenchServiceMeshProvider
from itbench.models.entries.domain import ITBenchDomain
from itbench.models.entries.waiter import ITBenchWaiters


class KubernetesTarget(BaseModel):
    """A logical Kubernetes resource reference, relative to the application that owns it."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(
        description="Kind of the Kubernetes resource (e.g. Deployment, Service, Secret).",
    )
    name: str = Field(
        description="Name of the Kubernetes resource.",
    )


class FaultTarget(BaseModel):
    """An application-relative target for a scenario fault injection.

    The API version and the namespace are not part of the scenario. They are resolved when the scenario runs.
    """

    model_config = ConfigDict(extra="forbid")

    application: str = Field(
        description="Slug of the application that owns the targeted resource.",
    )
    kubernetes: KubernetesTarget = Field(
        description="The Kubernetes resource to target for this injection.",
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
            "One for each target of the fault, in the same order: the kind at each position must be the one the fault "
            "declares there. Leave empty only for targetless faults."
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


class ApplicationKubernetesSettingsOverride(BaseModel):
    """Kubernetes settings that a scenario overrides."""

    model_config = ConfigDict(extra="forbid")

    namespace: str | None = Field(
        default=None,
        description="Namespace the application is deployed into, instead of the default of the application.",
    )


class ApplicationServiceMeshSettingsOverride(BaseModel):
    """Service mesh settings that a scenario overrides."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = Field(
        default=None,
        description="Whether the application is deployed into the service mesh, instead of the default.",
    )
    provider: ITBenchServiceMeshProvider | None = Field(
        default=None,
        description="Service mesh provider, instead of the default of the application.",
    )


class ApplicationSettingsOverride(BaseModel):
    """The settings of an application that a scenario overrides. What it leaves out keeps the application default."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: ApplicationKubernetesSettingsOverride | None = Field(
        default=None,
        description="Kubernetes settings to override.",
    )
    service_mesh: ApplicationServiceMeshSettingsOverride | None = Field(
        default=None,
        description="Service mesh settings to override.",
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
    settings: ApplicationSettingsOverride | None = Field(
        default=None,
        description="Settings that override the defaults of the application for this scenario.",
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
