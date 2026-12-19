"""Tests for the application entry model."""

import pytest

from pydantic import ValidationError

from itbench.models.entries.application import (
    ApplicationSettings,
    ITBenchLibraryApplicationEntry,
    ITBenchServiceMeshProvider,
)
from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.entries.scenario import (
    ApplicationKubernetesSettingsOverride,
    ApplicationServiceMeshSettingsOverride,
    ApplicationSettingsOverride,
)

_SETTINGS = ApplicationSettings.model_validate({"kubernetes": {"namespace": "demo"}})


def test_application_id_computation() -> None:
    app = ITBenchLibraryApplicationEntry(
        name="OpenTelemetry Demo Application",
        description="Demo microservices app",
        authors=["OpenTelemetry Authors"],
        platforms=[ITBenchPlatform.Kubernetes],
        repository="https://github.com/open-telemetry/opentelemetry-demo",
        settings=_SETTINGS,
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
        settings=_SETTINGS,
    )
    app2 = ITBenchLibraryApplicationEntry(
        name="App Two",
        description="App 2",
        authors=["Author 2"],
        platforms=[ITBenchPlatform.Kubernetes],
        repository="https://example.com/2",
        settings=_SETTINGS,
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
            settings=_SETTINGS,
            extra_field="disallowed",
        )


def test_application_settings_are_required() -> None:
    with pytest.raises(ValidationError, match="settings"):
        ITBenchLibraryApplicationEntry(
            name="App One",
            description="App 1",
            authors=["Author 1"],
            platforms=[ITBenchPlatform.Kubernetes],
            repository="https://example.com/1",
        )


def test_application_settings_default_the_service_mesh() -> None:
    assert _SETTINGS.kubernetes.namespace == "demo"
    assert _SETTINGS.service_mesh.enabled is False
    assert _SETTINGS.service_mesh.provider == ITBenchServiceMeshProvider.Istio


def test_application_settings_name_the_variables_of_the_applications_role() -> None:
    assert _SETTINGS.variables("bank-of-anthos") == {
        "applications_bank_of_anthos_namespace": "demo",
        "applications_bank_of_anthos_service_mesh_enabled": False,
    }


def test_application_settings_with_overrides_replace_only_what_is_set() -> None:
    overrides = ApplicationSettingsOverride(
        kubernetes=ApplicationKubernetesSettingsOverride(namespace="other"),
        service_mesh=ApplicationServiceMeshSettingsOverride(enabled=True),
    )

    result = _SETTINGS.with_overrides(overrides)

    assert result.kubernetes.namespace == "other"
    assert result.service_mesh.enabled is True
    assert result.service_mesh.provider == ITBenchServiceMeshProvider.Istio
    assert _SETTINGS.kubernetes.namespace == "demo"


def test_application_settings_with_empty_overrides_change_nothing() -> None:
    assert _SETTINGS.with_overrides(ApplicationSettingsOverride()) == _SETTINGS
    assert _SETTINGS.with_overrides(
        ApplicationSettingsOverride(kubernetes=ApplicationKubernetesSettingsOverride())
    ) == (_SETTINGS)
