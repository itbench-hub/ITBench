"""The JSON Schemas of the ITBench library files."""

import copy
import json

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import BaseModel

from itbench.library.fault import fault_library
from itbench.library.waiter import waiter_collection
from itbench.models.entries.application import ITBenchLibraryApplicationEntry
from itbench.models.entries.fault import ITBenchLibraryFaultEntry, TargetReference
from itbench.models.entries.scenario import ITBenchLibraryScenarioEntry
from itbench.models.entries.targets import ITBenchLibraryTargetsEntry
from itbench.models.entries.waiter import ITBenchWaiter
from itbench.models.kubernetes import KUBERNETES_OBJECT_CLASSES
from itbench.models.records.ground_truth import ITBenchScenarioGroundTruth
from itbench.repository import ITBenchRepository, repository


class ITBenchSchemas:
    """The JSON Schemas (Draft 2020-12) of the library files, written to ``schemas/json`` of the repository.

    The directory is resolved on every access. :meth:`generate` writes the schema of each library file model, one schema
    for each waiter, and one schema for each fault.
    """

    def __init__(
        self,
        repository: ITBenchRepository,
        faults: Mapping[str, ITBenchLibraryFaultEntry],
        waiters: Mapping[str, ITBenchWaiter],
    ) -> None:
        self._repository = repository
        self._faults = faults
        self._waiters = waiters

    @staticmethod
    def _model_schema(model: type[BaseModel]) -> dict[str, Any]:
        schema = model.model_json_schema()
        schema["$schema"] = Draft202012Validator.META_SCHEMA["$id"]
        return schema

    @staticmethod
    def _fault_schema(fault: ITBenchLibraryFaultEntry) -> dict[str, Any]:
        """The schema of a ``faults/*.yaml`` file for one fault.

        It builds on the schema of ``ITBenchLibraryFaultEntry`` with two additions:

        1. The ``TargetReference.kubernetes`` enum is constrained to the class names this fault declares in its
           ``targets`` list.
        2. The concrete ``KubernetesObject`` definitions for those class names are merged into ``$defs``, so readers of
           the schema can see what shape ``KubernetesWorkload``, ``KubernetesService`` and the others have without
           leaving the fault schema file.
        """
        schema = copy.deepcopy(ITBenchLibraryFaultEntry.model_json_schema())
        schema["$schema"] = Draft202012Validator.META_SCHEMA["$id"]
        schema["title"] = fault.name
        schema["description"] = fault.description

        kinds = list(dict.fromkeys(t.kubernetes for t in fault.targets))
        if kinds:
            schema["$defs"][TargetReference.__name__]["properties"]["kubernetes"]["enum"] = kinds

        for class_name in kinds or list(KUBERNETES_OBJECT_CLASSES):
            cls = KUBERNETES_OBJECT_CLASSES.get(class_name)
            if cls is None:
                continue
            kube_schema = cls.model_json_schema()
            kube_schema.pop("$schema", None)
            schema["$defs"][class_name] = kube_schema

        return schema

    @staticmethod
    def _write(path: Path, schema: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(schema, indent=4, sort_keys=True) + "\n", encoding="utf-8")

    @property
    def directory(self) -> Path:
        """Directory the schemas are written to. It may not exist."""
        return self._repository.schemas

    def generate(self) -> list[tuple[str, Path]]:
        """Write every schema file, and return what each one is and where it was written."""
        library = self.directory / "library"
        written: list[tuple[str, Path]] = []

        models: list[tuple[type[BaseModel], str]] = [
            (ITBenchLibraryApplicationEntry, "application.json"),
            (ITBenchLibraryFaultEntry, "fault.json"),
            (ITBenchScenarioGroundTruth, "ground_truth.json"),
            (ITBenchLibraryScenarioEntry, "scenario.json"),
            (ITBenchLibraryTargetsEntry, "targets.json"),
        ]
        for model, name in models:
            path = library / name
            self._write(path, self._model_schema(model))
            written.append((f"Exported {model.__name__} schema", path))

        for slug, waiter in sorted(self._waiters.items()):
            path = library / "waiters" / f"{slug}.json"
            self._write(path, self._model_schema(type(waiter)))
            written.append(("Exported waiter schema", path))

        for slug, fault in sorted(self._faults.items()):
            path = library / "faults" / f"{slug}.json"
            self._write(path, self._fault_schema(fault))
            written.append(("Exported fault schema", path))

        return written


schemas = ITBenchSchemas(repository, fault_library, waiter_collection)
