"""Application targets Pydantic models for ITBench."""

from pydantic import BaseModel, ConfigDict, Field

from itbench.models.entries.entry import ITBenchLibraryNamedEntry


class KubernetesTargets(BaseModel):
    """Names of Kubernetes resources, grouped by kind."""

    model_config = ConfigDict(extra="forbid")

    daemon_sets: list[str] = Field(
        default_factory=list,
        description="Names of the DaemonSets.",
        json_schema_extra={"uniqueItems": True},
    )
    deployments: list[str] = Field(
        default_factory=list,
        description="Names of the Deployments.",
        json_schema_extra={"uniqueItems": True},
    )
    gateways: list[str] = Field(
        default_factory=list,
        description="Names of the Gateways.",
        json_schema_extra={"uniqueItems": True},
    )
    horizontal_pod_autoscalers: list[str] = Field(
        default_factory=list,
        description="Names of the HorizontalPodAutoscalers.",
        json_schema_extra={"uniqueItems": True},
    )
    secrets: list[str] = Field(
        default_factory=list,
        description="Names of the Secrets.",
        json_schema_extra={"uniqueItems": True},
    )
    services: list[str] = Field(
        default_factory=list,
        description="Names of the Services.",
        json_schema_extra={"uniqueItems": True},
    )
    stateful_sets: list[str] = Field(
        default_factory=list,
        description="Names of the StatefulSets.",
        json_schema_extra={"uniqueItems": True},
    )

    def names(self, kind: str) -> list[str]:
        """The names of the resources of *kind*, such as ``Deployment``. A kind without a catalog has none."""
        return {
            "DaemonSet": self.daemon_sets,
            "Deployment": self.deployments,
            "Gateway": self.gateways,
            "HorizontalPodAutoscaler": self.horizontal_pod_autoscalers,
            "Secret": self.secrets,
            "Service": self.services,
            "StatefulSet": self.stateful_sets,
        }.get(kind, [])


class FaultTargets(BaseModel):
    """The resources of one origin."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: KubernetesTargets = Field(
        default_factory=KubernetesTargets,
        description="Kubernetes resources.",
    )


class ITBenchLibraryTargetsEntry(ITBenchLibraryNamedEntry):
    """The resources of an application that a fault can target.

    The entry has the id of the application it belongs to, which is how the two are linked.
    """

    model_config = ConfigDict(extra="forbid")

    application: str = Field(
        description="Id of the application the targets belong to.",
    )
    itbench: FaultTargets = Field(
        default_factory=FaultTargets,
        description="Resources that ITBench adds to the application.",
    )
    native: FaultTargets = Field(
        default_factory=FaultTargets,
        description="Resources that the application itself deploys.",
    )

    def has_kubernetes_target(self, kind: str, name: str) -> bool:
        """Whether the application, ITBench-added or native, has a Kubernetes resource of *kind* called *name*."""
        return name in self.itbench.kubernetes.names(kind) or name in self.native.kubernetes.names(kind)

    @property
    def name(self) -> str:
        """The application id, from which the entry id is derived."""
        return self.application
