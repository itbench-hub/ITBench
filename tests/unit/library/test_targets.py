"""Tests for the targets library."""

from pathlib import Path

import pytest

from itbench.library.application import application_library
from itbench.library.base import ITBenchLibraryError
from itbench.library.targets import ITBenchTargetsLibrary, targets_library
from itbench.models.entries.targets import ITBenchLibraryTargetsEntry
from itbench.repository import ITBenchRepository


def _write(directory: Path, filename: str, content: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_text(content, encoding="utf-8")


def test_the_library_of_the_repository_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ITBENCH_REPOSITORY_PATH", raising=False)

    assert len(targets_library) > 0
    for targets_id, targets in targets_library.items():
        assert targets.id == targets_id
        assert isinstance(targets, ITBenchLibraryTargetsEntry)


def test_every_targets_entry_belongs_to_an_application(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ITBENCH_REPOSITORY_PATH", raising=False)

    assert set(targets_library) <= set(application_library)


def test_directory_is_the_targets_of_the_repository(tmp_path: Path) -> None:
    library = ITBenchTargetsLibrary(ITBenchRepository(tmp_path))

    assert library.directory == tmp_path / "library" / "targets"


def test_targets_are_grouped_by_origin_and_kubernetes_kind(tmp_path: Path) -> None:
    _write(
        tmp_path / "library" / "targets",
        "shop.yaml",
        "application: shop\n"
        "itbench:\n"
        "  kubernetes:\n"
        "    secrets: [credentials]\n"
        "native:\n"
        "  kubernetes:\n"
        "    deployments: [web, api]\n"
        "    services: [web]\n",
    )

    targets = ITBenchTargetsLibrary(ITBenchRepository(tmp_path))["shop"]

    assert targets.itbench.kubernetes.secrets == ["credentials"]
    assert targets.native.kubernetes.deployments == ["web", "api"]
    assert targets.native.kubernetes.services == ["web"]
    assert targets.native.kubernetes.stateful_sets == []


def test_an_origin_may_be_left_out(tmp_path: Path) -> None:
    _write(tmp_path / "library" / "targets", "shop.yaml", "application: shop\n")

    targets = ITBenchTargetsLibrary(ITBenchRepository(tmp_path))["shop"]

    assert targets.itbench.kubernetes.deployments == []
    assert targets.native.kubernetes.deployments == []


@pytest.mark.parametrize(
    "content",
    [
        "native:\n  kubernetes:\n    deployments: [web]\n",
        "application: shop\nnative:\n  kubernetes:\n    service: [web]\n",
        "application: shop\nunknown: value\n",
    ],
    ids=["no-application", "unknown-kind", "unknown-field"],
)
def test_invalid_targets_are_rejected(tmp_path: Path, content: str) -> None:
    _write(tmp_path / "library" / "targets", "shop.yaml", content)
    library = ITBenchTargetsLibrary(ITBenchRepository(tmp_path))

    with pytest.raises(ITBenchLibraryError, match=r"shop\.yaml"):
        len(library)
