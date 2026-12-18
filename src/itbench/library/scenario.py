"""The scenario library of ITBench, and the scenarios it holds."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pydantic import ValidationError

from itbench.library.application import ITBenchApplicationLibrary, application_library
from itbench.library.base import ITBenchLibraryError
from itbench.library.fault import ITBenchFaultLibrary, fault_library
from itbench.models.entries.scenario import ITBenchLibraryScenarioEntry
from itbench.repository import ITBenchRepository, repository


@dataclass(frozen=True)
class ITBenchScenario:
    """A scenario of the library: what it deploys and which faults it injects.

    *id* is the number of its directory. *entry* is the validated content of its ``scenario.yaml``.
    """

    id: int
    directory: Path
    entry: ITBenchLibraryScenarioEntry

    @property
    def file(self) -> Path:
        """The ``scenario.yaml`` of the scenario."""
        return self.directory / "scenario.yaml"

    @property
    def extra_variables_file(self) -> Path:
        """The ``extra_variables.yaml`` of the scenario. It may not exist."""
        return self.directory / "extra_variables.yaml"

    @property
    def domains(self) -> list[str]:
        """The domains of the scenario, in file order."""
        return [domain.value for domain in self.entry.environment.domains]

    @property
    def application_ids(self) -> list[str]:
        """The ids of the applications of the scenario, in file order."""
        return [application.id for application in self.entry.environment.applications]

    @property
    def fault_ids(self) -> list[str]:
        """The ids of the injected faults, in file order. A fault that is injected twice is listed twice."""
        return [injection.id for fault in self.entry.faults for injection in fault.injections]

    @property
    def waiter_ids(self) -> list[str]:
        """The ids of the waiters, in file order, each fault's pre-injection waiters before its post-injection ones."""
        return [
            waiter.id
            for fault in self.entry.faults
            if fault.wait_for
            for waiter in (*fault.wait_for.pre_injection, *fault.wait_for.post_injection)
        ]

    @property
    def fault_groups(self) -> list[dict[str, Any]]:
        """The fault groups as the extra variables of ``manage_faults.yaml``, one mapping for each group.

        Only what ``scenario.yaml`` sets is passed on, so Ansible sees the same data as the file holds.
        """
        groups = self.entry.model_dump(mode="json", by_alias=True, exclude_unset=True)["faults"]
        return [
            {
                "injection_group": index,
                "injection_tasks": group["injections"],
                "pre_injection_tasks": (group.get("waitFor") or {}).get("preInjection", []),
                "post_injection_tasks": (group.get("waitFor") or {}).get("postInjection", []),
            }
            for index, group in enumerate(groups)
        ]

    def extra_variables(self) -> dict[str, Any]:
        """The variables of ``extra_variables.yaml``, or none when the scenario has no such file."""
        if not self.extra_variables_file.is_file():
            return {}
        return yaml.safe_load(self.extra_variables_file.read_text(encoding="utf-8")) or {}

    def summary(self) -> dict[str, Any]:
        """The id, domains, applications and faults of the scenario, as plain values."""
        return {
            "id": str(self.id),
            "domains": self.domains,
            "applications": self.application_ids,
            "faults": self.fault_ids,
        }


class ITBenchScenarioLibrary:
    """The scenarios in ``library/scenarios``, one numbered directory for each.

    The directory is resolved on every access and nothing is cached, so a scenario is read from disk each time it is
    asked for. A scenario loads only if its ``scenario.yaml`` validates and every fault and application it names is in
    the fault and application libraries.
    """

    def __init__(
        self, repository: ITBenchRepository, faults: ITBenchFaultLibrary, applications: ITBenchApplicationLibrary
    ) -> None:
        self._repository = repository
        self._faults = faults
        self._applications = applications

    @property
    def directory(self) -> Path:
        """Directory of the scenarios. It may not exist."""
        return self._repository.scenarios

    @property
    def ids(self) -> list[int]:
        """The ids of the scenario directories in numeric order. A missing library yields none."""
        if not self.directory.is_dir():
            return []
        return sorted(int(path.name) for path in self.directory.iterdir() if path.is_dir() and path.name.isdigit())

    @property
    def next_id(self) -> int:
        """The id that the next added scenario gets."""
        return max(self.ids, default=0) + 1

    def get(self, scenario_id: int) -> ITBenchScenario:
        """Load a scenario. Raises :class:`ITBenchLibraryError` when it has no file, or the file does not validate."""
        directory = self.directory / str(scenario_id)
        file = directory / "scenario.yaml"
        if not file.is_file():
            raise ITBenchLibraryError(f"Scenario {scenario_id} has no scenario.yaml in {self.directory}")
        try:
            document = yaml.safe_load(file.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ITBenchLibraryError(f"Failed to parse scenario.yaml of scenario {scenario_id}: {exc}") from exc
        if not isinstance(document, dict):
            raise ITBenchLibraryError(f"The scenario.yaml of scenario {scenario_id} must contain a YAML mapping")
        try:
            entry = ITBenchLibraryScenarioEntry.model_validate(document)
        except ValidationError as exc:
            raise ITBenchLibraryError(f"Invalid scenario {scenario_id}:\n{exc}") from exc

        scenario = ITBenchScenario(scenario_id, directory, entry)
        problems = [
            *(f"Unknown fault '{fault_id}'" for fault_id in sorted(set(scenario.fault_ids) - set(self._faults))),
            *(
                f"Unknown application '{application_id}'"
                for application_id in sorted(set(scenario.application_ids) - set(self._applications))
            ),
        ]
        if problems:
            raise ITBenchLibraryError(f"Invalid scenario {scenario_id}:\n" + "\n".join(f"  {p}" for p in problems))
        return scenario

    def scenarios(self, on_error: Callable[[int, ITBenchLibraryError], None] | None = None) -> list[ITBenchScenario]:
        """Every scenario that loads, in numeric order.

        Directories without a ``scenario.yaml`` are ignored. A scenario that does not load is skipped and reported
        through *on_error*.
        """
        scenarios: list[ITBenchScenario] = []
        for scenario_id in self.ids:
            if not (self.directory / str(scenario_id) / "scenario.yaml").is_file():
                continue
            try:
                scenarios.append(self.get(scenario_id))
            except ITBenchLibraryError as exc:
                if on_error is not None:
                    on_error(scenario_id, exc)
        return scenarios

    def add(self, entry: ITBenchLibraryScenarioEntry) -> ITBenchScenario:
        """Write *entry* as the ``scenario.yaml`` of a new scenario, which gets the next id, and return the scenario."""
        scenario_id = self.next_id
        scenario = ITBenchScenario(scenario_id, self.directory / str(scenario_id), entry)
        document: dict[str, Any] = entry.model_dump(
            mode="json",
            by_alias=True,
            exclude_none=True,
            exclude={"environment": {"applications": {"__all__": {"enabled"}}}},
        )
        header = "# yaml-language-server: $schema=../../../schemas/json/library/scenario.json\n"
        scenario.directory.mkdir(parents=True, exist_ok=True)
        scenario.file.write_text(
            f"{header}{yaml.dump(document, sort_keys=False, explicit_start=True, allow_unicode=True)}",
            encoding="utf-8",
        )
        return scenario

    def add_extra_variables(self, scenario: ITBenchScenario, variables: dict[str, Any]) -> Path:
        """Write *variables* as the ``extra_variables.yaml`` of *scenario* and return the path."""
        scenario.directory.mkdir(parents=True, exist_ok=True)
        scenario.extra_variables_file.write_text(
            yaml.dump(variables, sort_keys=True, explicit_start=True, allow_unicode=True), encoding="utf-8"
        )
        return scenario.extra_variables_file


scenario_library = ITBenchScenarioLibrary(repository, fault_library, application_library)
