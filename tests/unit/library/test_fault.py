"""Tests for the fault library."""

from pathlib import Path

import pytest
import yaml

from itbench.library.fault import ITBenchFaultLibrary, fault_library
from itbench.models.entries.fault import (
    ITBenchLibraryFaultEntry,
    PrometheusAlertNames,
    PrometheusAlertSignal,
    PrometheusSignals,
    Signals,
    Tags,
    TargetReference,
)
from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.kubernetes import KubernetesObjectKind
from itbench.repository import ITBenchRepository


def _fault(name: str = "Crash Pods") -> ITBenchLibraryFaultEntry:
    return ITBenchLibraryFaultEntry(
        name=name,
        description="Crashes all pods",
        expectation="Pods in CrashLoop",
        platform=ITBenchPlatform.Kubernetes,
        tags=[Tags.Deployment],
        resources=[],
        signals=Signals(
            prometheus=PrometheusSignals(
                alerts=[PrometheusAlertSignal(name=PrometheusAlertNames.KubePodCrashLooping)],
            ),
        ),
        targets=[TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload)],
    )


def test_the_library_of_the_repository_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ITBENCH_REPOSITORY_PATH", raising=False)

    assert len(fault_library) > 0
    for fault_id, fault in fault_library.items():
        assert fault.id == fault_id
        assert isinstance(fault, ITBenchLibraryFaultEntry)


def test_directory_is_the_faults_of_the_repository(tmp_path: Path) -> None:
    assert ITBenchFaultLibrary(ITBenchRepository(tmp_path)).directory == tmp_path / "library" / "faults"


def test_add_writes_the_fault_with_the_schema_header(tmp_path: Path) -> None:
    library = ITBenchFaultLibrary(ITBenchRepository(tmp_path))

    path = library.add(_fault())

    assert path == tmp_path / "library" / "faults" / "crash-pods.yaml"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# yaml-language-server: $schema=../../schemas/json/library/faults/crash-pods.json\n---\n")
    assert list(yaml.safe_load(text)) == [
        "description",
        "expectation",
        "name",
        "platform",
        "resources",
        "signals",
        "tags",
        "targets",
    ]


def test_an_added_fault_can_be_read_back(tmp_path: Path) -> None:
    library = ITBenchFaultLibrary(ITBenchRepository(tmp_path))
    fault = _fault()

    library.add(fault)

    assert library["crash-pods"].model_dump() == fault.model_dump()


def test_add_drops_the_cache(tmp_path: Path) -> None:
    library = ITBenchFaultLibrary(ITBenchRepository(tmp_path))
    library.add(_fault("First Fault"))
    assert list(library) == ["first-fault"]

    library.add(_fault("Second Fault"))

    assert list(library) == ["first-fault", "second-fault"]


def test_add_replaces_an_existing_fault(tmp_path: Path) -> None:
    library = ITBenchFaultLibrary(ITBenchRepository(tmp_path))
    library.add(_fault())
    changed = _fault()
    changed.description = "Changed"

    path = library.add(changed)

    assert yaml.safe_load(path.read_text(encoding="utf-8"))["description"] == "Changed"
