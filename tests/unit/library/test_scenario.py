"""Tests for the scenario library and the scenarios it holds."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from itbench.library.application import ITBenchApplicationLibrary
from itbench.library.base import ITBenchLibraryError
from itbench.library.fault import ITBenchFaultLibrary
from itbench.library.scenario import ITBenchScenario, ITBenchScenarioLibrary
from itbench.library.targets import ITBenchTargetsLibrary
from itbench.models.entries.domain import ITBenchDomain
from itbench.models.entries.fault import ITBenchLibraryFaultEntry, Tags, TargetReference
from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.entries.scenario import (
    Application,
    Environment,
    Fault,
    FaultInjection,
    FaultTarget,
    ITBenchLibraryScenarioEntry,
    KubernetesTarget,
)
from itbench.models.kubernetes import KubernetesObjectKind
from itbench.repository import ITBenchRepository

_FAULT = "scaled-to-zero-kubernetes-workload"
_OTHER_FAULT = "corrupted-kubernetes-secret-credentials"
_APPLICATION = "opentelemetry-demo"
_WORKLOAD = {"apiVersion": "apps/v1", "kind": "Deployment", "name": "email", "namespace": "otel-demo"}
_TARGET = {"application": _APPLICATION, "kubernetes": {"kind": "Deployment", "name": "email"}}
_SECRET_TARGET = {"application": _APPLICATION, "kubernetes": {"kind": "Secret", "name": "valkey-credentials"}}

_SCENARIO: dict[str, Any] = {
    "environment": {"applications": [{"id": _APPLICATION}], "domains": ["sre", "finops"]},
    "faults": [
        {
            "injections": [
                {"id": _FAULT, "targets": [_TARGET]},
                {"id": _OTHER_FAULT, "targets": [_SECRET_TARGET]},
            ],
            "waitFor": {
                "preInjection": [{"id": "pause-execution", "seconds": 5}],
                "postInjection": [{"id": "delete-workload-pods", "workload": _WORKLOAD}],
            },
        },
        {"injections": [{"id": _FAULT, "targets": [_TARGET]}]},
    ],
}


@pytest.fixture
def repository(library_root: Path) -> ITBenchRepository:
    return ITBenchRepository(library_root)


@pytest.fixture
def library(repository: ITBenchRepository) -> ITBenchScenarioLibrary:
    return ITBenchScenarioLibrary(
        repository,
        ITBenchFaultLibrary(repository),
        ITBenchApplicationLibrary(repository),
        ITBenchTargetsLibrary(repository),
    )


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


def _target(kind: str, name: str, application: str = _APPLICATION) -> dict[str, Any]:
    return {"application": application, "kubernetes": {"kind": kind, "name": name}}


def _write_targeted(
    repository: ITBenchRepository,
    *targets: dict[str, Any],
    fault: str = _FAULT,
    applications: list[dict[str, Any]] | None = None,
) -> None:
    _write_scenario(
        repository,
        1,
        {
            "environment": {"applications": [{"id": _APPLICATION}] if applications is None else applications},
            "faults": [{"injections": [{"id": fault, "targets": list(targets)}]}],
        },
    )


def _problems(library: ITBenchScenarioLibrary) -> str:
    with pytest.raises(ITBenchLibraryError) as excinfo:
        library.get(1)
    return str(excinfo.value)


def test_get_accepts_a_target_that_the_application_has_and_the_fault_accepts(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "email"))

    assert library.get(1).fault_ids == [_FAULT]


def test_get_accepts_a_target_that_only_the_itbench_part_of_the_application_has(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Secret", "valkey-credentials"), fault=_OTHER_FAULT)

    assert library.get(1).fault_ids == [_OTHER_FAULT]


def test_get_rejects_a_target_of_an_application_that_is_not_declared(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "email", "bank-of-anthos"))

    message = _problems(library)

    assert "Invalid scenario 1" in message
    assert f"Target bank-of-anthos/Deployment/email of fault '{_FAULT}'" in message
    assert "application 'bank-of-anthos' is not declared in the scenario" in message


def test_get_rejects_a_target_of_an_application_that_is_not_enabled(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "email"), applications=[{"id": _APPLICATION, "enabled": False}])

    message = _problems(library)

    assert f"application '{_APPLICATION}' is not enabled in the scenario" in message
    assert "no Deployment named" not in message


def test_get_rejects_a_target_that_the_application_does_not_have(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "no-such-workload"))

    message = _problems(library)

    assert f"Target {_APPLICATION}/Deployment/no-such-workload of fault '{_FAULT}'" in message
    assert f"application '{_APPLICATION}' has no Deployment named 'no-such-workload'" in message
    assert "does not accept kind" not in message


def test_get_rejects_a_name_that_the_application_has_only_for_another_kind(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    # 'valkey-credentials' is a Secret of the application, not a Deployment.
    _write_targeted(repository, _target("Deployment", "valkey-credentials"))

    assert f"application '{_APPLICATION}' has no Deployment named 'valkey-credentials'" in _problems(library)


def test_get_rejects_a_kind_that_the_fault_does_not_accept(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    # The Service 'email' exists, but the fault scales workloads.
    _write_targeted(repository, _target("Service", "email"))

    message = _problems(library)

    assert "the fault does not accept kind 'Service' (accepts: KubernetesWorkload)" in message
    assert "has no Service named" not in message


def test_get_rejects_a_kind_that_neither_the_application_nor_the_fault_knows(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("CronJob", "email"))

    message = _problems(library)

    assert f"application '{_APPLICATION}' has no CronJob named 'email'" in message
    assert "the fault does not accept kind 'CronJob'" in message


def test_get_rejects_a_target_of_an_application_without_targets(tmp_path: Path, repository: ITBenchRepository) -> None:
    empty = ITBenchRepository(tmp_path / "empty")
    empty.targets.mkdir(parents=True)
    library = ITBenchScenarioLibrary(
        repository, ITBenchFaultLibrary(repository), ITBenchApplicationLibrary(repository), ITBenchTargetsLibrary(empty)
    )
    _write_targeted(repository, _target("Deployment", "email"))

    assert f"application '{_APPLICATION}' has no targets" in _problems(library)


def test_get_reports_every_invalid_target_at_once(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(
        repository,
        _target("Service", "email"),
        _target("Deployment", "no-such-workload"),
        _target("Deployment", "email", "bank-of-anthos"),
    )

    message = _problems(library)

    assert message.count("\n  Target ") == 3
    assert f"{_APPLICATION}/Service/email" in message
    assert f"{_APPLICATION}/Deployment/no-such-workload" in message
    assert "bank-of-anthos/Deployment/email" in message
    assert f"{_APPLICATION}/Deployment/email" not in message


def test_get_reports_the_targets_of_every_injection_and_fault_block(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(
        repository,
        1,
        {
            "environment": {"applications": [{"id": _APPLICATION}]},
            "faults": [
                {"injections": [{"id": _FAULT, "targets": [_target("Deployment", "first")]}]},
                {
                    "injections": [
                        {"id": _FAULT, "targets": [_target("Deployment", "email")]},
                        {"id": _OTHER_FAULT, "targets": [_target("Deployment", "second")]},
                    ]
                },
            ],
        },
    )

    message = _problems(library)

    assert f"Deployment/first of fault '{_FAULT}'" in message
    assert f"Deployment/second of fault '{_OTHER_FAULT}'" in message
    assert "has no Deployment named 'second'" in message
    assert "the fault does not accept kind 'Deployment' (accepts: KubernetesSecret)" in message
    assert "Deployment/email" not in message


def test_get_names_the_position_of_an_invalid_target(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "no-such-workload"))

    assert f"of fault '{_FAULT}' (position 1): application" in _problems(library)


def test_get_rejects_an_injection_without_the_targets_of_its_fault(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository)

    assert f"Fault '{_FAULT}' takes 1 target(s) (KubernetesWorkload, in this order), but the injection has 0" in (
        _problems(library)
    )


def test_get_rejects_an_injection_with_more_targets_than_its_fault_takes(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "email"), _target("Deployment", "email"))

    message = _problems(library)

    assert f"Fault '{_FAULT}' takes 1 target(s) (KubernetesWorkload, in this order), but the injection has 2" in message
    assert "does not accept kind" not in message


_TWO_TARGET_FAULT = "two-target-fault"


@pytest.fixture
def two_target_library(tmp_path: Path, repository: ITBenchRepository) -> ITBenchScenarioLibrary:
    """A scenario library whose faults are only a fault that takes a workload first and a service second."""
    faults = ITBenchFaultLibrary(ITBenchRepository(tmp_path / "two-target"))
    faults.add(
        ITBenchLibraryFaultEntry(
            name="Two Target Fault",
            description="d",
            expectation="e",
            platform=ITBenchPlatform.Kubernetes,
            tags=[Tags.Deployment],
            targets=[
                TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload),
                TargetReference(kubernetes=KubernetesObjectKind.KubernetesService),
            ],
        )
    )
    return ITBenchScenarioLibrary(
        repository, faults, ITBenchApplicationLibrary(repository), ITBenchTargetsLibrary(repository)
    )


def test_get_accepts_the_targets_of_a_fault_in_its_order(
    repository: ITBenchRepository, two_target_library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "email"), _target("Service", "email"), fault=_TWO_TARGET_FAULT)

    assert two_target_library.get(1).fault_ids == [_TWO_TARGET_FAULT]


def test_get_rejects_the_targets_of_a_fault_in_the_wrong_order(
    repository: ITBenchRepository, two_target_library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Service", "email"), _target("Deployment", "email"), fault=_TWO_TARGET_FAULT)

    message = _problems(two_target_library)

    assert (
        f"Target {_APPLICATION}/Service/email of fault '{_TWO_TARGET_FAULT}' (position 1): "
        "the fault does not accept kind 'Service' (accepts: KubernetesWorkload)"
    ) in message
    assert (
        f"Target {_APPLICATION}/Deployment/email of fault '{_TWO_TARGET_FAULT}' (position 2): "
        "the fault does not accept kind 'Deployment' (accepts: KubernetesService)"
    ) in message


def test_get_rejects_too_few_targets_for_a_fault_with_several(
    repository: ITBenchRepository, two_target_library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "email"), fault=_TWO_TARGET_FAULT)

    message = _problems(two_target_library)

    assert (
        f"Fault '{_TWO_TARGET_FAULT}' takes 2 target(s) (KubernetesWorkload, KubernetesService, in this order), "
        "but the injection has 1"
    ) in message
    assert "does not accept kind" not in message


def test_get_reports_unknown_references_before_it_checks_the_targets(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "no-such-workload"), fault="no-such-fault")

    message = _problems(library)

    assert "Unknown fault 'no-such-fault'" in message
    assert "no-such-workload" not in message


def test_scenarios_skips_a_scenario_with_an_invalid_target(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_targeted(repository, _target("Deployment", "no-such-workload"))
    skipped: list[int] = []

    assert library.scenarios(on_error=lambda scenario_id, exc: skipped.append(scenario_id)) == []
    assert skipped == [1]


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
    assert library.fault_groups(scenario) == []


def test_summary_is_made_of_plain_values(repository: ITBenchRepository, library: ITBenchScenarioLibrary) -> None:
    _write_scenario(repository, 7)

    assert library.get(7).summary() == {
        "id": "7",
        "domains": ["sre", "finops"],
        "applications": [_APPLICATION],
        "faults": [_FAULT, _OTHER_FAULT, _FAULT],
    }


def _namespace(repository: ITBenchRepository, application: str = _APPLICATION) -> str:
    """The default namespace of *application* in the application library."""
    return ITBenchApplicationLibrary(repository)[application].settings.kubernetes.namespace


def _resolved(namespace: str) -> dict[str, Any]:
    return {"apiVersion": "apps/v1", "kind": "Deployment", "name": "email", "namespace": namespace}


def _resolved_secret(namespace: str) -> dict[str, Any]:
    return {"apiVersion": "v1", "kind": "Secret", "name": "valkey-credentials", "namespace": namespace}


def _scenario_with(
    repository: ITBenchRepository,
    library: ITBenchScenarioLibrary,
    *,
    settings: dict[str, Any] | None = None,
    extra_variables: dict[str, Any] | None = None,
    enabled: bool = True,
    target: dict[str, Any] = _TARGET,
) -> ITBenchScenario:
    """A scenario with one targeted injection. It is not loaded with ``get``, so its target is not validated."""
    application: dict[str, Any] = {"id": _APPLICATION, "enabled": enabled}
    if settings is not None:
        application["settings"] = settings
    document = {
        "environment": {"applications": [application]},
        "faults": [{"injections": [{"id": _FAULT, "targets": [target]}]}],
    }
    directory = _write_scenario(repository, 1, document)
    if extra_variables is not None:
        (directory / "extra_variables.yaml").write_text(yaml.safe_dump(extra_variables), encoding="utf-8")
    return ITBenchScenario(1, directory, ITBenchLibraryScenarioEntry.model_validate(document))


def test_a_target_resolves_to_the_default_namespace_of_its_application(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    scenario = _scenario_with(repository, library)

    resolved = library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])

    assert resolved == _resolved(_namespace(repository))


def test_the_settings_of_the_scenario_override_the_default_namespace(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    scenario = _scenario_with(repository, library, settings={"kubernetes": {"namespace": "from-settings"}})

    resolved = library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])

    assert resolved["namespace"] == "from-settings"


def test_the_extra_variables_override_the_settings_and_the_default_namespace(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    scenario = _scenario_with(
        repository,
        library,
        settings={"kubernetes": {"namespace": "from-settings"}},
        extra_variables={"applications_opentelemetry_demo_namespace": "from-extra-variables"},
    )

    resolved = library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])

    assert resolved["namespace"] == "from-extra-variables"


def test_extra_variables_of_another_application_do_not_change_the_namespace(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    scenario = _scenario_with(repository, library, extra_variables={"applications_bank_of_anthos_namespace": "other"})

    resolved = library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])

    assert resolved["namespace"] == _namespace(repository)


@pytest.mark.parametrize(
    ("kind", "api_version"),
    [
        ("Deployment", "apps/v1"),
        ("StatefulSet", "apps/v1"),
        ("DaemonSet", "apps/v1"),
        ("Service", "v1"),
        ("Secret", "v1"),
        ("HorizontalPodAutoscaler", "autoscaling/v2"),
        ("Gateway", "gateway.networking.k8s.io/v1"),
    ],
)
def test_the_api_version_of_a_target_follows_from_its_kind(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary, kind: str, api_version: str
) -> None:
    target = {"application": _APPLICATION, "kubernetes": {"kind": kind, "name": "x"}}
    scenario = _scenario_with(repository, library, target=target)

    resolved = library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])

    assert resolved == {
        "apiVersion": api_version,
        "kind": kind,
        "name": "x",
        "namespace": _namespace(repository),
    }


def test_a_target_of_a_cluster_scoped_kind_has_no_namespace(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    target = {"application": _APPLICATION, "kubernetes": {"kind": "Namespace", "name": "x"}}
    scenario = _scenario_with(repository, library, target=target)

    resolved = library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])

    assert resolved == {"apiVersion": "v1", "kind": "Namespace", "name": "x"}


def test_a_target_of_an_unsupported_kind_is_rejected(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    target = {"application": _APPLICATION, "kubernetes": {"kind": "CronJob", "name": "x"}}
    scenario = _scenario_with(repository, library, target=target)

    with pytest.raises(ITBenchLibraryError, match="Unsupported Kubernetes kind 'CronJob'"):
        library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])


def test_a_target_of_an_application_that_is_not_enabled_is_rejected(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    scenario = _scenario_with(repository, library, enabled=False)

    with pytest.raises(ITBenchLibraryError, match=f"Application '{_APPLICATION}' .* is not enabled"):
        library.resolve_target(scenario, scenario.entry.faults[0].injections[0].targets[0])


def test_application_variables_are_the_settings_with_the_extra_variables_on_top(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    scenario = _scenario_with(
        repository,
        library,
        settings={"service_mesh": {"enabled": True}},
        extra_variables={"applications_opentelemetry_demo_namespace": "from-extra-variables", "replicas": 3},
    )

    assert library.application_variables(scenario) == {
        "applications_opentelemetry_demo_namespace": "from-extra-variables",
        "applications_opentelemetry_demo_service_mesh_enabled": True,
        "replicas": 3,
    }


def test_application_variables_leave_out_an_application_that_is_not_enabled(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    scenario = _scenario_with(repository, library, enabled=False)

    assert library.application_variables(scenario) == {}


def test_fault_groups_hand_ansible_the_file_with_its_targets_resolved(
    repository: ITBenchRepository, library: ITBenchScenarioLibrary
) -> None:
    _write_scenario(repository, 7)

    assert library.fault_groups(library.get(7)) == [
        {
            "injection_group": 0,
            "injection_tasks": [
                {"id": _FAULT, "targets": [{"kubernetes": _resolved(_namespace(repository))}]},
                {"id": _OTHER_FAULT, "targets": [{"kubernetes": _resolved_secret(_namespace(repository))}]},
            ],
            "pre_injection_tasks": [{"id": "pause-execution", "seconds": 5}],
            "post_injection_tasks": [{"id": "delete-workload-pods", "workload": _WORKLOAD}],
        },
        {
            "injection_group": 1,
            "injection_tasks": [{"id": _FAULT, "targets": [{"kubernetes": _resolved(_namespace(repository))}]}],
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
        faults=[
            Fault(
                injections=[
                    FaultInjection(
                        id=_FAULT,
                        targets=[
                            FaultTarget(
                                application=_APPLICATION, kubernetes=KubernetesTarget(kind="Deployment", name="email")
                            )
                        ],
                    )
                ]
            )
        ],
    )

    scenario = library.add(entry)

    assert scenario.id == 5
    assert scenario.file == repository.scenarios / "5" / "scenario.yaml"
    text = scenario.file.read_text(encoding="utf-8")
    assert text.startswith("# yaml-language-server: $schema=../../../schemas/json/library/scenario.json\n---\n")
    assert yaml.safe_load(text) == {
        "environment": {"applications": [{"id": _APPLICATION}], "domains": ["sre"]},
        "faults": [{"injections": [{"id": _FAULT, "targets": [_TARGET]}]}],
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
