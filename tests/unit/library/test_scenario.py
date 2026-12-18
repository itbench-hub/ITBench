"""Tests for the scenario library and the scenarios it holds."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from itbench.library.application import ITBenchApplicationLibrary
from itbench.library.base import ITBenchLibraryError
from itbench.library.fault import ITBenchFaultLibrary
from itbench.library.scenario import ITBenchScenarioLibrary
from itbench.models.entries.domain import ITBenchDomain
from itbench.models.entries.scenario import Application, Environment, Fault, FaultInjection, ITBenchLibraryScenarioEntry
from itbench.repository import ITBenchRepository

_FAULT = "scaled-to-zero-kubernetes-workload"
_OTHER_FAULT = "corrupted-kubernetes-secret-credentials"
_APPLICATION = "opentelemetry-demo"
_WORKLOAD = {"apiVersion": "apps/v1", "kind": "Deployment", "name": "email", "namespace": "otel-demo"}

_SCENARIO: dict[str, Any] = {
    "environment": {"applications": [{"id": _APPLICATION}], "domains": ["sre", "finops"]},
    "faults": [
        {
            "injections": [
                {"id": _FAULT, "targets": [{"kubernetes": _WORKLOAD}]},
                {"id": _OTHER_FAULT},
            ],
            "waitFor": {
                "preInjection": [{"id": "pause-execution", "seconds": 5}],
                "postInjection": [{"id": "delete-workload-pods", "workload": _WORKLOAD}],
            },
        },
        {"injections": [{"id": _FAULT}]},
    ],
}


@pytest.fixture
def repository(library_root: Path) -> ITBenchRepository:
    return ITBenchRepository(library_root)


@pytest.fixture
def library(repository: ITBenchRepository) -> ITBenchScenarioLibrary:
    return ITBenchScenarioLibrary(repository, ITBenchFaultLibrary(repository), ITBenchApplicationLibrary(repository))


def _write(repository: ITBenchRepository, scenario_id: int | str, content: str) -> Path:
    directory = repository.scenarios / str(scenario_id)
    directory.mkdir(parents=True)
    (directory / "scenario.yaml").write_text(content, encoding="utf-8")
    return directory


def _write_scenario(repository: ITBenchRepository, scenario_id: int | str, data: dict[str, Any] | None = None) -> Path:
    return _write(repository, scenario_id, yaml.safe_dump(data or _SCENARIO))


def test_ids_are_numeric_and_ordered(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    for name in ("10", "2", "notes"):
        (repository.scenarios / name).mkdir(parents=True)
    (repository.scenarios / "3").write_text("a file", encoding="utf-8")

    assert library.ids == [2, 10]
    assert library.next_id == 11


def test_a_missing_library_has_no_scenarios(library: ITBenchScenarioLibrary) -> None:
    assert library.ids == []
    assert library.next_id == 1
    assert library.scenarios() == []


def test_get_loads_the_scenario(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    directory = _write_scenario(repository, 5)

    scenario = library.get(5)

    assert scenario.id == 5
    assert scenario.directory == directory
    assert scenario.file == directory / "scenario.yaml"
    assert scenario.extra_variables_file == directory / "extra_variables.yaml"


def test_get_reports_a_scenario_without_a_file(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    (repository.scenarios / "1").mkdir(parents=True)

    with pytest.raises(ITBenchLibraryError, match=r"Scenario 1 has no scenario\.yaml"):
        library.get(1)
    with pytest.raises(ITBenchLibraryError, match=r"Scenario 2 has no scenario\.yaml"):
        library.get(2)


def test_get_reports_invalid_yaml(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    _write(repository, 1, "a: [unclosed")

    with pytest.raises(ITBenchLibraryError, match=r"Failed to parse scenario\.yaml of scenario 1"):
        library.get(1)


@pytest.mark.parametrize("content", ["", "- a\n- b\n"])
def test_get_reports_a_file_that_is_not_a_mapping(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary, content: str
) -> None:
    _write(repository, 1, content)

    with pytest.raises(ITBenchLibraryError, match="must contain a YAML mapping"):
        library.get(1)


def test_get_reports_a_scenario_that_does_not_validate(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(repository, 1, {"environment": {}, "faults": [{}]})

    with pytest.raises(ITBenchLibraryError, match="Invalid scenario 1"):
        library.get(1)


def test_get_rejects_an_unknown_fault_and_an_unknown_application(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(
        repository,
        1,
        {
            "environment": {"applications": [{"id": "no-such-application"}]},
            "faults": [{"injections": [{"id": "no-such-fault"}]}],
        },
    )

    with pytest.raises(ITBenchLibraryError) as excinfo:
        library.get(1)

    assert "Unknown fault 'no-such-fault'" in str(excinfo.value)
    assert "Unknown application 'no-such-application'" in str(excinfo.value)


def test_scenarios_skips_and_reports_the_scenarios_that_do_not_load(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write(repository, 1, ": invalid: yaml: [")
    _write(repository, 2, "")
    _write_scenario(repository, 10)
    _write_scenario(repository, 4)
    (repository.scenarios / "3").mkdir()
    skipped: list[int] = []

    scenarios = library.scenarios(on_error=lambda scenario_id, exc: skipped.append(scenario_id))

    assert [scenario.id for scenario in scenarios] == [4, 10]
    assert skipped == [1, 2]


def test_scenarios_without_a_callback_skips_silently(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write(repository, 1, "")

    assert library.scenarios() == []


def test_the_scenario_is_read_from_disk_each_time(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    directory = _write_scenario(repository, 1)
    assert library.get(1).fault_ids == [_FAULT, _OTHER_FAULT, _FAULT]

    (directory / "scenario.yaml").write_text(yaml.safe_dump({"environment": {}, "faults": []}), encoding="utf-8")

    assert library.get(1).fault_ids == []


def test_the_scenario_lists_what_it_references(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    _write_scenario(repository, 7)

    scenario = library.get(7)

    assert scenario.domains == ["sre", "finops"]
    assert scenario.application_ids == [_APPLICATION]
    assert scenario.fault_ids == [_FAULT, _OTHER_FAULT, _FAULT]
    assert scenario.waiter_ids == ["pause-execution", "delete-workload-pods"]


def test_a_scenario_without_waiters_or_faults_lists_none(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(repository, 1, {"environment": {}, "faults": []})

    scenario = library.get(1)

    assert scenario.domains == []
    assert scenario.application_ids == []
    assert scenario.fault_ids == []
    assert scenario.waiter_ids == []
    assert scenario.fault_groups == []


def test_summary_is_made_of_plain_values(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    _write_scenario(repository, 7)

    assert library.get(7).summary() == {
        "id": "7",
        "domains": ["sre", "finops"],
        "applications": [_APPLICATION],
        "faults": [_FAULT, _OTHER_FAULT, _FAULT],
    }


def test_fault_groups_hand_ansible_what_the_file_holds(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(repository, 7)

    assert library.get(7).fault_groups == [
        {
            "injection_group": 0,
            "injection_tasks": [{"id": _FAULT, "targets": [{"kubernetes": _WORKLOAD}]}, {"id": _OTHER_FAULT}],
            "pre_injection_tasks": [{"id": "pause-execution", "seconds": 5}],
            "post_injection_tasks": [{"id": "delete-workload-pods", "workload": _WORKLOAD}],
        },
        {
            "injection_group": 1,
            "injection_tasks": [{"id": _FAULT}],
            "pre_injection_tasks": [],
            "post_injection_tasks": [],
        },
    ]


def test_extra_variables_are_empty_without_a_file(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(repository, 1)

    assert library.get(1).extra_variables() == {}


def test_extra_variables_are_read_from_the_file(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    directory = _write_scenario(repository, 1)
    (directory / "extra_variables.yaml").write_text("replicas: 3\n", encoding="utf-8")

    assert library.get(1).extra_variables() == {"replicas": 3}


def test_add_writes_the_next_scenario(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    _write_scenario(repository, 4)
    entry = ITBenchLibraryScenarioEntry(
        environment=Environment(
            applications=[Application(id=_APPLICATION)], domains=[ITBenchDomain.SiteReliabilityEngineering]
        ),
        faults=[Fault(injections=[FaultInjection(id=_FAULT)])],
    )

    scenario = library.add(entry)

    assert scenario.id == 5
    assert scenario.file == repository.scenarios / "5" / "scenario.yaml"
    text = scenario.file.read_text(encoding="utf-8")
    assert text.startswith("# yaml-language-server: $schema=../../../schemas/json/library/scenario.json\n---\n")
    assert yaml.safe_load(text) == {
        "environment": {"applications": [{"id": _APPLICATION}], "domains": ["sre"]},
        "faults": [{"injections": [{"id": _FAULT, "targets": []}]}],
    }
    assert library.get(5).fault_ids == [_FAULT]


def test_add_extra_variables_writes_into_the_scenario(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(repository, 1)
    scenario = library.get(1)

    path = library.add_extra_variables(scenario, {"replicas": 3, "enabled": True})

    assert path == repository.scenarios / "1" / "extra_variables.yaml"
    assert path.read_text(encoding="utf-8") == "---\nenabled: true\nreplicas: 3\n"
    assert scenario.extra_variables() == {"enabled": True, "replicas": 3}
