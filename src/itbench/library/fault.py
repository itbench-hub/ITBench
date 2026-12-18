"""The fault library of ITBench."""

from pathlib import Path
from typing import Any

import yaml

from itbench.library.base import ITBenchLibrary
from itbench.models.entries.fault import ITBenchLibraryFaultEntry
from itbench.repository import ITBenchRepository, repository


class ITBenchFaultLibrary(ITBenchLibrary[ITBenchLibraryFaultEntry]):
    """The faults in ``library/faults``, keyed by fault id."""

    def __init__(self, repository: ITBenchRepository) -> None:
        super().__init__(repository, ITBenchLibraryFaultEntry, "fault")

    @property
    def directory(self) -> Path:
        """Directory of the fault files. It may not exist."""
        return self._repository.faults

    def add(self, fault: ITBenchLibraryFaultEntry) -> Path:
        """Write *fault* as ``<fault id>.yaml``, replacing an existing file, and return the path."""
        document: dict[str, Any] = fault.model_dump(mode="json", by_alias=True, exclude={"id"}, exclude_none=True)
        header = f"# yaml-language-server: $schema=../../schemas/json/library/faults/{fault.id}.json\n"
        path = self.directory / f"{fault.id}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"{header}{yaml.dump(document, sort_keys=False, explicit_start=True, allow_unicode=True)}",
            encoding="utf-8",
        )
        self._cache = None
        return path


fault_library = ITBenchFaultLibrary(repository)
