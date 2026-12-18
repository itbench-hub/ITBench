"""Tests for ITBenchScenarioGroundTruth model and components."""

from datetime import UTC, datetime

import pytest

from pydantic import ValidationError

from itbench.models.entries.fault import (
    PrometheusAlertNames,
    PrometheusAlertSignal,
)
from itbench.models.records.ground_truth import (
    Change,
    EntityGroup,
    GroundTruthField,
    Injection,
    ITBenchScenarioGroundTruth,
    Solution,
    SolutionStep,
    UnchangedEntityGroup,
    UnchangedKubernetesObject,
)

_DEPLOYMENT = {"apiVersion": "apps/v1", "kind": "Deployment", "name": "frontend", "namespace": "default"}


def _injection(**overrides: object) -> dict:
    injection: dict = {
        "fault": {"group": 0, "id": "scaled-to-zero-kubernetes-workload", "index": 0},
        "finished": True,
        "started": "2026-12-02T16:00:00Z",
    }
    injection.update(overrides)
    return injection


def _run(*injections: dict) -> dict:
    return {"injections": list(injections), "source": {"newest_row_at": "2026-12-02T16:15:00Z"}}


def _step(**overrides: object) -> dict:
    step: dict = {"action": "restore", "description": "Set spec.replicas back to 1.", "object": _DEPLOYMENT}
    step.update(overrides)
    return step


def _solution(**overrides: object) -> dict:
    solution: dict = {"id": "restore", "rating": "preferred", "steps": [_step()], "strategy": "restore"}
    solution.update(overrides)
    return solution


def test_ground_truth_valid() -> None:
    gt = ITBenchScenarioGroundTruth.model_validate(
        _run(
            _injection(
                ended="2026-12-02T16:00:07Z",
                entities={
                    "faulted": {
                        "kubernetes": [
                            {
                                **_DEPLOYMENT,
                                "action": "modified",
                                "root_cause": True,
                                "paths": ["$.spec.replicas"],
                                "changes": [
                                    {"path": "$.spec.replicas", "operation": "changed", "before": 1, "after": 0},
                                ],
                                "observed_changes": [
                                    {"path": "$.status.replicas", "operation": "changed", "before": 1, "after": 0},
                                ],
                                "unmatched_paths": [],
                            }
                        ]
                    }
                },
                solutions=[_solution(steps=[_step(fields=[{"path": "$.spec.replicas", "value": 1}])])],
            )
        )
    )
    injection = gt.injections[0]
    assert injection.fault.id == "scaled-to-zero-kubernetes-workload"
    assert injection.finished is True
    faulted = injection.entities.faulted.kubernetes[0]
    assert faulted.root_cause is True
    assert faulted.paths == ["$.spec.replicas"]
    assert faulted.changes[0].after == 0
    assert faulted.observed_changes[0].path == "$.status.replicas"
    [solution] = injection.solutions
    assert (solution.id, solution.strategy, solution.rating) == ("restore", "restore", "preferred")
    assert solution.domains == []
    assert solution.steps[0].fields == [GroundTruthField(path="$.spec.replicas", value=1)]
    assert injection.entities.impacted.kubernetes == []
    assert injection.entities.deployed.kubernetes == []
    assert injection.entities.unchanged.kubernetes == []
    assert injection.entities.waited.kubernetes == []
    assert gt.source.newest_row_at == datetime(2026, 12, 2, 16, 15, tzinfo=UTC)


def test_ground_truth_deployed_and_waited_groups() -> None:
    injection = Injection.model_validate(
        _injection(
            entities={
                "deployed": {"kubernetes": [{"kind": "Pod", "name": "debug", "namespace": "default"}]},
                "waited": {"kubernetes": [_DEPLOYMENT]},
            }
        )
    )
    assert injection.entities.deployed.kubernetes[0].name == "debug"
    assert injection.entities.waited.kubernetes[0].name == "frontend"


def test_ground_truth_unfinished_injection_has_no_entities_or_solutions() -> None:
    injection = Injection.model_validate(_injection(finished=False))
    assert injection.finished is False
    assert injection.ended is None
    assert injection.entities.faulted.kubernetes == []
    assert injection.solutions == []


def test_ground_truth_counts_the_unfinished_injections() -> None:
    gt = ITBenchScenarioGroundTruth.model_validate(
        _run(_injection(), _injection(finished=False), _injection(finished=False))
    )

    assert gt.unfinished_injections == 2


def test_ground_truth_requires_injections_and_source() -> None:
    with pytest.raises(ValidationError):
        ITBenchScenarioGroundTruth.model_validate({"injections": []})
    with pytest.raises(ValidationError):
        ITBenchScenarioGroundTruth.model_validate({"source": {}})


def test_ground_truth_signals_from_dict() -> None:
    gt = ITBenchScenarioGroundTruth.model_validate(
        _run(
            _injection(
                signals={
                    "prometheus": {"alerts": [{"name": "KubePodNotReady", "state": "pending"}]},
                    "kubernetes": {"policy_reports": [{"policy": "require-limits", "status": "fail"}]},
                }
            )
        )
    )
    signals = gt.injections[0].signals
    assert signals.prometheus.alerts[0].state == "pending"
    assert signals.kubernetes.policy_reports[0].status == "fail"


def test_ground_truth_legacy_top_level_entities_rejected() -> None:
    with pytest.raises(ValidationError):
        ITBenchScenarioGroundTruth.model_validate({**_run(), "entities": {"faulted": {"kubernetes": []}}})


@pytest.mark.parametrize("key", ["started_at", "ended_at"])
def test_ground_truth_legacy_injection_times_rejected(key: str) -> None:
    with pytest.raises(ValidationError):
        Injection.model_validate(_injection(**{key: "2026-12-02T16:00:07Z"}))


def test_ground_truth_entities_extra_group_forbidden() -> None:
    with pytest.raises(ValidationError):
        Injection.model_validate(_injection(entities={"primary": {"kubernetes": []}}))


def test_ground_truth_faulted_requires_action_and_root_cause() -> None:
    with pytest.raises(ValidationError):
        Injection.model_validate(
            _injection(entities={"faulted": {"kubernetes": [{"kind": "Deployment", "name": "frontend"}]}})
        )
    with pytest.raises(ValidationError):
        Injection.model_validate(
            _injection(
                entities={"faulted": {"kubernetes": [{"action": "modified", "kind": "Deployment", "name": "frontend"}]}}
            )
        )


def test_ground_truth_faulted_unknown_action_rejected() -> None:
    with pytest.raises(ValidationError):
        Injection.model_validate(
            _injection(
                entities={
                    "faulted": {
                        "kubernetes": [
                            {"action": "patched", "kind": "Deployment", "name": "frontend", "root_cause": True}
                        ]
                    }
                }
            )
        )


def test_ground_truth_cluster_scoped_faulted_object_has_no_namespace() -> None:
    injection = Injection.model_validate(
        _injection(
            entities={
                "faulted": {
                    "kubernetes": [{"action": "modified", "kind": "Node", "name": "worker-1", "root_cause": False}]
                }
            },
        )
    )
    assert injection.entities.faulted.kubernetes[0].namespace is None
    assert injection.entities.faulted.kubernetes[0].paths == []


def test_ground_truth_entity_group_unknown_type_forbidden() -> None:
    with pytest.raises(ValidationError):
        EntityGroup.model_validate({"host": []})


def test_ground_truth_change_accepts_json_values() -> None:
    change = Change.model_validate(
        {"path": "$.spec.selector", "operation": "added", "after": {"matchLabels": {"app": "frontend"}}}
    )
    assert change.before is None
    assert change.after == {"matchLabels": {"app": "frontend"}}


def test_ground_truth_change_requires_operation() -> None:
    with pytest.raises(ValidationError):
        Change.model_validate({"path": "$.spec.replicas"})


def test_ground_truth_solution_with_ordered_steps_and_domains() -> None:
    solution = Solution.model_validate(
        _solution(
            domains=["sre", "finops"],
            steps=[
                _step(action="recreate", manifest={"kind": "Service"}),
                _step(action="update", description="Correct it."),
            ],
        )
    )
    assert [step.action for step in solution.steps] == ["recreate", "update"]
    assert solution.steps[0].manifest == {"kind": "Service"}
    assert solution.steps[0].fields == []
    assert solution.steps[0].unset == []
    assert solution.domains == ["sre", "finops"]


def test_ground_truth_solution_unknown_domain_rejected() -> None:
    with pytest.raises(ValidationError):
        Solution.model_validate(_solution(domains=["legal"]))


@pytest.mark.parametrize("missing", ["id", "rating", "steps", "strategy"])
def test_ground_truth_solution_requires_its_fields(missing: str) -> None:
    content = _solution()
    del content[missing]
    with pytest.raises(ValidationError):
        Solution.model_validate(content)


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"rating": "flawed"}, id="rating"),
        pytest.param({"strategy": "guess"}, id="strategy"),
    ],
)
def test_ground_truth_solution_unknown_values_rejected(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        Solution.model_validate(_solution(**overrides))


def test_ground_truth_delete_step_can_be_nonpreferred() -> None:
    solution = Solution.model_validate(
        _solution(rating="nonpreferred", steps=[_step(action="delete", description="Delete the Deployment.")])
    )
    assert solution.rating == "nonpreferred"


def test_ground_truth_step_unknown_action_rejected() -> None:
    with pytest.raises(ValidationError):
        SolutionStep.model_validate(_step(action="reboot"))


def test_ground_truth_step_requires_an_object() -> None:
    content = _step()
    del content["object"]
    with pytest.raises(ValidationError):
        SolutionStep.model_validate(content)


def test_ground_truth_unchanged_fields() -> None:
    group = UnchangedEntityGroup.model_validate(
        {
            "kubernetes": [
                {
                    **_DEPLOYMENT,
                    "fields": [
                        {"path": "$.spec.template.spec.containers[?(@.name=='server')].name", "value": "server"}
                    ],
                },
                {"apiVersion": "v1", "kind": "ConfigMap", "name": "settings", "namespace": "default"},
            ]
        }
    )
    with_fields, without_fields = group.kubernetes
    assert with_fields.fields == [
        GroundTruthField(path="$.spec.template.spec.containers[?(@.name=='server')].name", value="server")
    ]
    assert without_fields.fields == []


def test_ground_truth_unchanged_field_accepts_json_values() -> None:
    obj = UnchangedKubernetesObject.model_validate(
        {
            "kind": "Deployment",
            "name": "frontend",
            "fields": [{"path": "$.spec.selector", "value": {"matchLabels": {"app": "frontend"}}}],
        }
    )
    assert obj.fields[0].value == {"matchLabels": {"app": "frontend"}}


def test_ground_truth_unchanged_field_requires_path_and_value() -> None:
    with pytest.raises(ValidationError):
        GroundTruthField.model_validate({"path": "$.spec.replicas"})


def test_ground_truth_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        PrometheusAlertSignal(
            name=PrometheusAlertNames.KubePodCrashLooping,
            extra_field="invalid",
        )
