"""Tests for the application entry model."""

import pytest

from pydantic import ValidationError

from itbench.models.entries.application import ITBenchLibraryApplicationEntry
from itbench.models.entries.platform import ITBenchPlatform


def test_application_id_computation() -> None:
    app = ITBenchLibraryApplicationEntry(
        name="OpenTelemetry Demo Application",
        description="Demo microservices app",
        authors=["OpenTelemetry Authors"],
        platforms=[ITBenchPlatform.Kubernetes],
        repository="https://github.com/open-telemetry/opentelemetry-demo",
    )
    assert app.id == "opentelemetry-demo-application"
    assert app.aliases == []
    assert app.resources is None


def test_application_aliases_default_factory() -> None:
    app1 = ITBenchLibraryApplicationEntry(
        name="App One",
        description="App 1",
        authors=["Author 1"],
        platforms=[ITBenchPlatform.Kubernetes],
        repository="https://example.com/1",
    )
    app2 = ITBenchLibraryApplicationEntry(
        name="App Two",
        description="App 2",
        authors=["Author 2"],
        platforms=[ITBenchPlatform.Kubernetes],
        repository="https://example.com/2",
    )
    app1.aliases.append("alias1")
    assert app2.aliases == []


def test_application_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        ITBenchLibraryApplicationEntry(
            name="App One",
            description="App 1",
            authors=["Author 1"],
            platforms=[ITBenchPlatform.Kubernetes],
            repository="https://example.com/1",
            extra_field="disallowed",
        )
