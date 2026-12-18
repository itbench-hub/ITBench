"""Tests for the application library."""

from pathlib import Path

import pytest

from itbench.library.application import ITBenchApplicationLibrary, application_library
from itbench.models.entries.application import ITBenchLibraryApplicationEntry
from itbench.repository import ITBenchRepository


def test_the_library_of_the_repository_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ITBENCH_REPOSITORY_PATH", raising=False)

    assert len(application_library) > 0
    for app_id, app in application_library.items():
        assert app.id == app_id
        assert isinstance(app, ITBenchLibraryApplicationEntry)
        assert len(app.authors) > 0
        assert len(app.platforms) > 0
        assert app.repository.startswith("http")


def test_directory_is_the_applications_of_the_repository(tmp_path: Path) -> None:
    library = ITBenchApplicationLibrary(ITBenchRepository(tmp_path))

    assert library.directory == tmp_path / "library" / "applications"
