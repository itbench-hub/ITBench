"""The targets library of ITBench."""

from pathlib import Path

from itbench.library.base import ITBenchLibrary
from itbench.models.entries.targets import ITBenchLibraryTargetsEntry
from itbench.repository import ITBenchRepository, repository


class ITBenchTargetsLibrary(ITBenchLibrary[ITBenchLibraryTargetsEntry]):
    """The targets in ``library/targets``, keyed by the id of the application they belong to."""

    def __init__(self, repository: ITBenchRepository) -> None:
        super().__init__(repository, ITBenchLibraryTargetsEntry, "targets")

    @property
    def directory(self) -> Path:
        """Directory of the targets files. It may not exist."""
        return self._repository.targets


targets_library = ITBenchTargetsLibrary(repository)
