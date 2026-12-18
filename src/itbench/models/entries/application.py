"""Application Pydantic models for ITBench."""

from pydantic import ConfigDict, Field

from itbench.models.entries.entry import ITBenchLibraryNamedEntry
from itbench.models.entries.platform import ITBenchPlatform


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
