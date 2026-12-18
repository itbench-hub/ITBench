"""Base class of the libraries that keep one YAML file for each entry in a directory of the repository."""

from abc import abstractmethod
from collections.abc import Iterator, Mapping
from pathlib import Path

import yaml

from itbench.models.entries.entry import ITBenchLibraryNamedEntry
from itbench.repository import ITBenchRepository


class ITBenchLibraryError(ValueError):
    """Raised when one or more library files cannot be loaded."""


class ITBenchLibrary[T: ITBenchLibraryNamedEntry](Mapping[str, T]):
    """A read-only mapping, keyed by entry id, of the entries in one directory of the repository.

    The directory is resolved on every access, and the entries are loaded on first access and cached for that
    directory, so a changed ``ITBENCH_REPOSITORY_PATH`` loads the entries of the new directory. Loading is strict: all
    files are attempted, and if any fails to parse or validate, or two files share an id, one
    :class:`ITBenchLibraryError` names every problem. Library files are curated in the repository, so a bad one is a
    bug that must not be skipped silently.
    """

    def __init__(self, repository: ITBenchRepository, model: type[T], kind: str) -> None:
        self._repository = repository
        self._model = model
        self._kind = kind
        self._cache: tuple[Path, dict[str, T]] | None = None

    @property
    @abstractmethod
    def directory(self) -> Path:
        """Directory of the library files. It may not exist."""

    def __getitem__(self, key: str) -> T:
        return self._entries()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._entries())

    def __len__(self) -> int:
        return len(self._entries())

    def _entries(self) -> dict[str, T]:
        directory = self.directory
        if self._cache is None or self._cache[0] != directory:
            self._cache = (directory, self._load(directory))
        return self._cache[1]

    def _load(self, directory: Path) -> dict[str, T]:
        if not directory.exists():
            raise FileNotFoundError(f"{self._kind.capitalize()} library directory not found: {directory}")

        entries: dict[str, T] = {}
        source: dict[str, str] = {}
        problems: list[str] = []

        for path in sorted(directory.glob("*.yaml")):
            try:
                entry = self._model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
            except Exception as exc:
                reason = "\n".join(f"    {line}" for line in str(exc).splitlines())
                problems.append(f"  {path.name}:\n{reason}")
                continue

            if entry.id in entries:
                problems.append(
                    f"  {path.name}: duplicate {self._kind} id '{entry.id}' (already defined in {source[entry.id]})"
                )
                continue
            entries[entry.id] = entry
            source[entry.id] = path.name

        if problems:
            raise ITBenchLibraryError(f"Invalid {self._kind} file(s) in {directory}:\n" + "\n".join(problems))

        return entries
