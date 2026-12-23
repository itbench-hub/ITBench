"""Tests for itbench.schema."""

import json

from pathlib import Path
from typing import Any

from itbench.library.fault import fault_library
from itbench.library.waiter import waiter_collection
from itbench.models.entries.fault import ITBenchLibraryFaultEntry, Tags, TargetReference
from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.kubernetes import KubernetesObjectKind
from itbench.repository import ITBenchRepository
from itbench.schema import ITBenchSchemas

_MODEL_FILES = ("application.json", "fault.json", "ground_truth.json", "scenario.json", "targets.json")


def _schemas(tmp_path: Path, faults: dict[str, ITBenchLibraryFaultEntry] | None = None) -> ITBenchSchemas:
    return ITBenchSchemas(ITBenchRepository(tmp_path), faults or {}, waiter_collection)


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _fault_with_targets() -> tuple[str, ITBenchLibraryFaultEntry]:
    return next((slug, fault) for slug, fault in sorted(fault_library.items()) if fault.targets)


def test_directory_follows_the_repository(tmp_path: Path) -> None:
    assert _schemas(tmp_path).directory == tmp_path / "schemas" / "json"


def test_generate_writes_the_model_schemas(tmp_path: Path) -> None:
    _schemas(tmp_path).generate()

    for name in _MODEL_FILES:
        assert isinstance(_read(tmp_path / "schemas" / "json" / "library" / name), dict)


def test_generate_injects_draft_2020_12(tmp_path: Path) -> None:
    _schemas(tmp_path).generate()

    schema = _read(tmp_path / "schemas" / "json" / "library" / "fault.json")
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_generate_files_end_with_a_newline(tmp_path: Path) -> None:
    _schemas(tmp_path).generate()

    for name in _MODEL_FILES:
        assert (tmp_path / "schemas" / "json" / "library" / name).read_text(encoding="utf-8").endswith("\n")


def test_generate_writes_one_schema_for_each_waiter(tmp_path: Path) -> None:
    _schemas(tmp_path).generate()

    for waiter_id in waiter_collection:
        assert "properties" in _read(tmp_path / "schemas" / "json" / "library" / "waiters" / f"{waiter_id}.json")


def test_generate_writes_one_schema_for_each_fault(tmp_path: Path) -> None:
    _schemas(tmp_path, dict(fault_library)).generate()

    for slug in fault_library:
        assert "properties" in _read(tmp_path / "schemas" / "json" / "library" / "faults" / f"{slug}.json")


def test_generate_reports_every_file_it_wrote(tmp_path: Path) -> None:
    slug, fault = _fault_with_targets()

    written = _schemas(tmp_path, {slug: fault}).generate()

    base = tmp_path / "schemas" / "json" / "library"
    assert [path for _, path in written] == [
        *(base / name for name in _MODEL_FILES),
        *(base / "waiters" / f"{waiter_id}.json" for waiter_id in sorted(waiter_collection)),
        base / "faults" / f"{slug}.json",
    ]
    assert written[-1][0] == "Exported fault schema"
    assert all(path.is_file() for _, path in written)


def test_fault_schema_sets_title_and_description(tmp_path: Path) -> None:
    slug, fault = _fault_with_targets()

    _schemas(tmp_path, {slug: fault}).generate()

    data = _read(tmp_path / "schemas" / "json" / "library" / "faults" / f"{slug}.json")
    assert data["title"] == fault.name
    assert data["description"] == fault.description


def test_fault_schema_constrains_the_kubernetes_enum(tmp_path: Path) -> None:
    slug, fault = _fault_with_targets()

    _schemas(tmp_path, {slug: fault}).generate()

    data = _read(tmp_path / "schemas" / "json" / "library" / "faults" / f"{slug}.json")
    enum = data["$defs"][TargetReference.__name__]["properties"]["kubernetes"]["enum"]
    assert enum == [t.kubernetes for t in fault.targets]


def test_fault_schema_lists_each_kubernetes_kind_once(tmp_path: Path) -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Two Workloads Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        tags=[Tags.Deployment],
        targets=[
            TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload),
            TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload),
        ],
    )

    _schemas(tmp_path, {fault.id: fault}).generate()

    data = _read(tmp_path / "schemas" / "json" / "library" / "faults" / f"{fault.id}.json")
    assert data["$defs"][TargetReference.__name__]["properties"]["kubernetes"]["enum"] == ["KubernetesWorkload"]
    assert "uniqueItems" not in data["properties"]["targets"]


def test_fault_schema_merges_the_kubernetes_definitions(tmp_path: Path) -> None:
    slug, fault = _fault_with_targets()

    _schemas(tmp_path, {slug: fault}).generate()

    data = _read(tmp_path / "schemas" / "json" / "library" / "faults" / f"{slug}.json")
    for target in fault.targets:
        assert target.kubernetes in data["$defs"]
