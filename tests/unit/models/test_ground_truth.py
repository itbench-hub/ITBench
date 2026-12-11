"""Tests for GroundTruth model and components."""

import pytest

from pydantic import ValidationError

from itbench.models.fault import (
    PrometheusAlertNames,
    PrometheusAlertSignal,
)
from itbench.models.ground_truth import (
    GroundTruth,
    GroundTruthChange,
    GroundTruthEntityGroup,
    GroundTruthField,
    GroundTruthInjection,
    GroundTruthSolution,
    GroundTruthUnchangedEntityGroup,
    GroundTruthUnchangedKubernetesObject,
)


def _injection(**overrides: object) -> dict:
    injection: dict = {
        "fault": {"group": 0, "id": "scaled-to-zero-kubernetes-workload", "index": 0},
        "finished": True,
        "started_at": "2026-12-02T16:00:00Z",
    }
    injection.update(overrides)
    return injection


def _run(*injections: dict) -> dict:
    return {"injections": list(injections), "source": {"snapshot": "2026-12-02T16-15-00.000000"}}


def test_ground_truth_valid() -> None:
    gt = GroundTruth.model_validate(
        _run(
            _injection(
                ended_at="2026-12-02T16:00:07Z",
                entities={
                    "faulted": {
                        "kubernetes": [
                            {
                                "action": "modified",
                                "apiVersion": "apps/v1",
                                "kind": "Deployment",
                                "name": "frontend",
                                "namespace": "default",
                                "changes": [
                                    {"path": "spec.replicas", "operation": "changed", "before": 1, "after": 0},
                                ],
                                "solutions": [
                                    {
                                        "action": "restore",
                                        "description": "Set spec.replicas back to 1.",
                                        "rating": "preferred",
                                        "fields": [{"path": "spec.replicas", "value": 1}],
                                    }
                                ],
                            }
                        ]
                    }
                },
            )
        )
    )
    injection = gt.injections[0]
    assert injection.fault.id == "scaled-to-zero-kubernetes-workload"
    assert injection.finished is True
    faulted = injection.entities.faulted.kubernetes[0]
    assert faulted.changes[0].after == 0
    assert faulted.solutions[0].rating == "preferred"
    assert faulted.solutions[0].fields == [GroundTruthField(path="spec.replicas", value=1)]
    assert injection.entities.impacted.kubernetes == []
    assert injection.entities.deployed.kubernetes == []
    assert injection.entities.unchanged.kubernetes == []
    assert gt.source.snapshot == "2026-12-02T16-15-00.000000"


def test_ground_truth_deployed_group() -> None:
    injection = GroundTruthInjection.model_validate(
        _injection(
            entities={
                "deployed": {"kubernetes": [{"kind": "Pod", "name": "debug", "namespace": "default"}]},
            }
        )
    )
    assert injection.entities.deployed.kubernetes[0].name == "debug"


def test_ground_truth_unfinished_injection_has_no_entities() -> None:
    injection = GroundTruthInjection.model_validate(_injection(finished=False))
    assert injection.finished is False
    assert injection.ended_at is None
    assert injection.entities.faulted.kubernetes == []


def test_ground_truth_requires_injections_and_source() -> None:
    with pytest.raises(ValidationError):
        GroundTruth.model_validate({"injections": []})
    with pytest.raises(ValidationError):
        GroundTruth.model_validate({"source": {"snapshot": "x"}})


def test_ground_truth_signals_from_dict() -> None:
    gt = GroundTruth.model_validate(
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
        GroundTruth.model_validate({**_run(), "entities": {"faulted": {"kubernetes": []}}})


def test_ground_truth_entities_extra_group_forbidden() -> None:
    with pytest.raises(ValidationError):
        GroundTruthInjection.model_validate(_injection(entities={"primary": {"kubernetes": []}}))


def test_ground_truth_faulted_requires_action() -> None:
    with pytest.raises(ValidationError):
        GroundTruthInjection.model_validate(
            _injection(entities={"faulted": {"kubernetes": [{"kind": "Deployment", "name": "frontend"}]}})
        )


def test_ground_truth_faulted_unknown_action_rejected() -> None:
    with pytest.raises(ValidationError):
        GroundTruthInjection.model_validate(
            _injection(
                entities={"faulted": {"kubernetes": [{"action": "patched", "kind": "Deployment", "name": "frontend"}]}}
            )
        )


def test_ground_truth_cluster_scoped_faulted_object_has_no_namespace() -> None:
    injection = GroundTruthInjection.model_validate(
        _injection(
            entities={"faulted": {"kubernetes": [{"action": "modified", "kind": "Node", "name": "worker-1"}]}},
        )
    )
    assert injection.entities.faulted.kubernetes[0].namespace is None


def test_ground_truth_entity_group_unknown_type_forbidden() -> None:
    with pytest.raises(ValidationError):
        GroundTruthEntityGroup.model_validate({"host": []})


def test_ground_truth_change_accepts_json_values() -> None:
    change = GroundTruthChange.model_validate(
        {"path": "spec.selector", "operation": "added", "after": {"matchLabels": {"app": "frontend"}}}
    )
    assert change.before is None
    assert change.after == {"matchLabels": {"app": "frontend"}}


def test_ground_truth_change_requires_operation() -> None:
    with pytest.raises(ValidationError):
        GroundTruthChange.model_validate({"path": "spec.replicas"})


def test_ground_truth_solution_recreate_holds_manifest() -> None:
    solution = GroundTruthSolution.model_validate(
        {
            "action": "recreate",
            "description": "Create the Service again.",
            "manifest": {"kind": "Service"},
            "rating": "preferred",
        }
    )
    assert solution.manifest == {"kind": "Service"}
    assert solution.fields == []


def test_ground_truth_solution_unknown_action_rejected() -> None:
    with pytest.raises(ValidationError):
        GroundTruthSolution.model_validate({"action": "reboot", "description": "x", "rating": "preferred"})


def test_ground_truth_solution_requires_rating() -> None:
    with pytest.raises(ValidationError):
        GroundTruthSolution.model_validate({"action": "delete", "description": "x"})


def test_ground_truth_solution_unknown_rating_rejected() -> None:
    with pytest.raises(ValidationError):
        GroundTruthSolution.model_validate({"action": "delete", "description": "x", "rating": "flawed"})


def test_ground_truth_delete_solution_can_be_nonpreferred() -> None:
    solution = GroundTruthSolution.model_validate(
        {"action": "delete", "description": "Delete the ConfigMap.", "rating": "nonpreferred"}
    )
    assert solution.rating == "nonpreferred"


def test_ground_truth_unchanged_fields() -> None:
    group = GroundTruthUnchangedEntityGroup.model_validate(
        {
            "kubernetes": [
                {
                    "apiVersion": "apps/v1",
                    "kind": "Deployment",
                    "name": "frontend",
                    "namespace": "default",
                    "fields": [{"path": "spec.template.spec.containers[0].name", "value": "server"}],
                },
                {"apiVersion": "v1", "kind": "ConfigMap", "name": "settings", "namespace": "default"},
            ]
        }
    )
    with_fields, without_fields = group.kubernetes
    assert with_fields.fields == [GroundTruthField(path="spec.template.spec.containers[0].name", value="server")]
    assert without_fields.fields == []


def test_ground_truth_unchanged_field_accepts_json_values() -> None:
    obj = GroundTruthUnchangedKubernetesObject.model_validate(
        {
            "kind": "Deployment",
            "name": "frontend",
            "fields": [{"path": "spec.selector", "value": {"matchLabels": {"app": "frontend"}}}],
        }
    )
    assert obj.fields[0].value == {"matchLabels": {"app": "frontend"}}


def test_ground_truth_unchanged_field_requires_path_and_value() -> None:
    with pytest.raises(ValidationError):
        GroundTruthField.model_validate({"path": "spec.replicas"})


def test_ground_truth_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        PrometheusAlertSignal(
            name=PrometheusAlertNames.KubePodCrashLooping,
            extra_field="invalid",
        )
