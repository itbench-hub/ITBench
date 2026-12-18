"""The application library of ITBench."""

from pathlib import Path

from itbench.library.base import ITBenchLibrary
from itbench.models.entries.application import ITBenchLibraryApplicationEntry
from itbench.repository import ITBenchRepository, repository


class ITBenchApplicationLibrary(ITBenchLibrary[ITBenchLibraryApplicationEntry]):
    """The applications in ``library/applications``, keyed by application id."""

    def __init__(self, repository: ITBenchRepository) -> None:
        super().__init__(repository, ITBenchLibraryApplicationEntry, "application")

    @property
    def directory(self) -> Path:
        """Directory of the application files. It may not exist."""
        return self._repository.applications


application_library = ITBenchApplicationLibrary(repository)
