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


def test_the_settings_of_the_library_match_the_defaults_of_the_applications_role(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The role is still run without the CLI, so its defaults must not drift from the library settings."""
    monkeypatch.delenv("ITBENCH_REPOSITORY_PATH", raising=False)
    defaults = ITBenchRepository().read_applications_defaults()

    for app_id, app in application_library.items():
        for key, value in app.settings.variables(app_id).items():
            assert defaults.get(key) == value, f"{key} of the role differs from the library settings of {app_id}"


def test_directory_is_the_applications_of_the_repository(tmp_path: Path) -> None:
    library = ITBenchApplicationLibrary(ITBenchRepository(tmp_path))

    assert library.directory == tmp_path / "library" / "applications"
