"""Tests for the shared library base: the strict directory loader and its cache."""

from pathlib import Path

import pytest

from itbench.library.base import ITBenchLibrary, ITBenchLibraryError
from itbench.models.entries.entry import ITBenchLibraryNamedEntry
from itbench.repository import ITBenchRepository


class _Item(ITBenchLibraryNamedEntry):
    name: str


class _ItemLibrary(ITBenchLibrary[_Item]):
    def __init__(self, repository: ITBenchRepository) -> None:
        super().__init__(repository, _Item, "item")

    @property
    def directory(self) -> Path:
        return self._repository.root / "items"


def _write(directory: Path, filename: str, content: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_text(content, encoding="utf-8")


def test_entries_are_keyed_by_id_and_other_files_are_ignored(tmp_path: Path) -> None:
    _write(tmp_path / "items", "a.yaml", "name: Alpha\n")
    _write(tmp_path / "items", "b.yaml", "name: Beta\n")
    _write(tmp_path / "items", "notes.txt", "not yaml, ignored")

    library = _ItemLibrary(ITBenchRepository(tmp_path))

    assert sorted(library) == ["alpha", "beta"]
    assert len(library) == 2
    assert "beta" in library
    assert library["alpha"].name == "Alpha"


def test_nothing_is_read_until_the_first_access(tmp_path: Path) -> None:
    library = _ItemLibrary(ITBenchRepository(tmp_path))

    _write(tmp_path / "items", "a.yaml", "name: Alpha\n")

    assert list(library) == ["alpha"]


def test_missing_directory_surfaces_on_access(tmp_path: Path) -> None:
    library = _ItemLibrary(ITBenchRepository(tmp_path))

    with pytest.raises(FileNotFoundError, match="Item library directory not found"):
        len(library)


def test_every_invalid_file_is_reported_at_once(tmp_path: Path) -> None:
    _write(tmp_path / "items", "good.yaml", "name: Good\n")
    _write(tmp_path / "items", "bad-one.yaml", "name: [unclosed\n")
    _write(tmp_path / "items", "bad-two.yaml", "other: value\n")
    library = _ItemLibrary(ITBenchRepository(tmp_path))

    with pytest.raises(ITBenchLibraryError) as excinfo:
        len(library)

    message = str(excinfo.value)
    assert "Invalid item file(s)" in message
    assert "bad-one.yaml" in message
    assert "bad-two.yaml" in message
    assert "good.yaml" not in message


def test_a_file_that_is_not_a_mapping_is_rejected(tmp_path: Path) -> None:
    _write(tmp_path / "items", "list.yaml", "- a\n- b\n")
    library = _ItemLibrary(ITBenchRepository(tmp_path))

    with pytest.raises(ITBenchLibraryError, match=r"list\.yaml"):
        len(library)


def test_duplicate_ids_are_rejected(tmp_path: Path) -> None:
    _write(tmp_path / "items", "a.yaml", "name: Same\n")
    _write(tmp_path / "items", "b.yaml", "name: SAME\n")
    library = _ItemLibrary(ITBenchRepository(tmp_path))

    with pytest.raises(ITBenchLibraryError) as excinfo:
        len(library)

    message = str(excinfo.value)
    assert "b.yaml" in message
    assert "duplicate item id 'same'" in message
    assert "a.yaml" in message


def test_entries_are_cached_for_the_same_directory(tmp_path: Path) -> None:
    _write(tmp_path / "items", "a.yaml", "name: Alpha\n")
    library = _ItemLibrary(ITBenchRepository(tmp_path))
    assert list(library) == ["alpha"]

    _write(tmp_path / "items", "b.yaml", "name: Beta\n")

    assert list(library) == ["alpha"]


def test_a_changed_repository_path_reloads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "one" / "items", "a.yaml", "name: Alpha\n")
    _write(tmp_path / "two" / "items", "b.yaml", "name: Beta\n")
    library = _ItemLibrary(ITBenchRepository())

    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path / "one"))
    assert list(library) == ["alpha"]

    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path / "two"))
    assert list(library) == ["beta"]
