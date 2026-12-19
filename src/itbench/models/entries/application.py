"""Application Pydantic models for ITBench."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from itbench.models.entries.entry import ITBenchLibraryNamedEntry
from itbench.models.entries.platform import ITBenchPlatform


class ITBenchServiceMeshProvider(StrEnum):
    """Supported service mesh providers."""

    Istio = "istio"


class ApplicationKubernetesSettings(BaseModel):
    """Kubernetes settings of an application."""

    model_config = ConfigDict(extra="forbid")

    namespace: str = Field(
        description="Namespace the application is deployed into.",
    )


class ApplicationServiceMeshSettings(BaseModel):
    """Service mesh settings of an application."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=False,
        description="Whether the application is deployed into the service mesh.",
    )
    provider: ITBenchServiceMeshProvider = Field(
        default=ITBenchServiceMeshProvider.Istio,
        description="Service mesh provider of the application.",
    )


class ApplicationSettings(BaseModel):
    """The settings of an application. A scenario overrides them one by one."""

    model_config = ConfigDict(extra="forbid")

    kubernetes: ApplicationKubernetesSettings = Field(
        description="Kubernetes settings.",
    )
    service_mesh: ApplicationServiceMeshSettings = Field(
        default_factory=ApplicationServiceMeshSettings,
        description="Service mesh settings.",
    )

    def variables(self, application_id: str) -> dict[str, Any]:
        """The settings as the variables of the ``applications`` role, e.g. ``applications_bank_of_anthos_namespace``."""
        prefix = f"applications_{application_id.replace('-', '_')}"
        return {
            f"{prefix}_namespace": self.kubernetes.namespace,
            f"{prefix}_service_mesh_enabled": self.service_mesh.enabled,
        }

    def with_overrides(self, overrides: BaseModel) -> ApplicationSettings:
        """A copy with the settings that *overrides* sets. What it leaves unset, or ``None``, keeps its value."""
        data = self.model_dump()
        for section, values in overrides.model_dump(exclude_none=True).items():
            data[section].update(values)
        return type(self).model_validate(data)


class ITBenchLibraryApplicationEntry(ITBenchLibraryNamedEntry):
    """A single entry in the application catalog."""

    model_config = ConfigDict(extra="forbid")

    aliases: list[str] = Field(
        default_factory=list,
        description="Alternate names for the application.",
        json_schema_extra={"uniqueItems": True},
    )
    authors: list[str] = Field(
        description="Authors of the application.",
        json_schema_extra={"uniqueItems": True},
    )
    description: str = Field(
        description="Description of the application.",
    )
    name: str = Field(
        description="Name of the application.",
    )
    platforms: list[ITBenchPlatform] = Field(
        description="Supported platforms for the application.",
        json_schema_extra={"uniqueItems": True},
    )
    repository: str = Field(
        description="Repository URL of the application.",
    )
    resources: list[str] | None = Field(
        default=None,
        description="Related documentation or resource URLs.",
        json_schema_extra={"uniqueItems": True},
    )
    settings: ApplicationSettings = Field(
        description="Default settings of the application, which a scenario can override.",
    )
