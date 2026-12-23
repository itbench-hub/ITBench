"""Tests for Fault model and lifecycle statuses."""

import pytest

from pydantic import ValidationError

from itbench.library.fault import fault_library
from itbench.models.entries.fault import (
    ConvertedStatus,
    ITBenchLibraryFaultEntry,
    PrometheusAlertNames,
    PrometheusAlertSignal,
    PrometheusSignals,
    RetiredStatus,
    Signals,
    Status,
    Tags,
    TargetReference,
)
from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.kubernetes import KubernetesObjectKind


def _crash_looping_signals() -> Signals:
    return Signals(
        prometheus=PrometheusSignals(alerts=[PrometheusAlertSignal(name=PrometheusAlertNames.KubePodCrashLooping)])
    )


def test_active_fault_requires_tags_targets() -> None:
    # Missing tags
    with pytest.raises(ValidationError, match="Non-retired faults must define at least one tag"):
        ITBenchLibraryFaultEntry(
            name="Test Fault",
            description="Test fault description",
            expectation="Expected pod crash",
            platform=ITBenchPlatform.Kubernetes,
            signals=_crash_looping_signals(),
            tags=[],
            targets=[TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload)],
        )

    # Missing targets
    with pytest.raises(ValidationError, match="Non-retired faults must define at least one target"):
        ITBenchLibraryFaultEntry(
            name="Test Fault",
            description="Test fault description",
            expectation="Expected pod crash",
            platform=ITBenchPlatform.Kubernetes,
            signals=_crash_looping_signals(),
            tags=[Tags.Deployment],
            targets=[],
        )


def test_fault_targets_keep_their_order_and_may_repeat_a_kind() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Ordered Targets Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        tags=[Tags.Deployment],
        targets=[
            TargetReference(kubernetes=KubernetesObjectKind.KubernetesService),
            TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload),
            TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload),
        ],
    )

    assert [target.kubernetes for target in fault.targets] == [
        KubernetesObjectKind.KubernetesService,
        KubernetesObjectKind.KubernetesWorkload,
        KubernetesObjectKind.KubernetesWorkload,
    ]


def test_active_fault_without_signals_is_valid() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Signal Free Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        tags=[Tags.Deployment],
        targets=[TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload)],
    )
    assert fault.alert_names == []
    assert fault.signals.kubernetes.policy_reports == []


def test_alert_signal_state_defaults_to_firing() -> None:
    signal = PrometheusAlertSignal(name=PrometheusAlertNames.KubePodCrashLooping)
    assert signal.state == "firing"


@pytest.mark.parametrize("name", ["KubeDeploymentReplicasMismatch", "KubeDeploymentRolloutStuck"])
def test_alert_signal_accepts_deployment_alerts(name: str) -> None:
    signal = PrometheusAlertSignal.model_validate({"name": name})
    assert signal.name == PrometheusAlertNames(name)


def test_quota_fault_declares_a_deployment_alert() -> None:
    fault = fault_library["insufficient-kubernetes-resource-quota"]
    assert fault.alert_names == [PrometheusAlertNames.KubeDeploymentReplicasMismatch]


def test_policy_report_signal() -> None:
    signals = Signals.model_validate(
        {"kubernetes": {"policy_reports": [{"policy": "require-limits", "status": "pass"}]}}
    )
    assert signals.kubernetes.policy_reports[0].policy == "require-limits"
    assert signals.kubernetes.policy_reports[0].status == "pass"


def test_policy_report_signal_has_no_resource_field() -> None:
    with pytest.raises(ValidationError):
        Signals.model_validate({"kubernetes": {"policy_reports": [{"policy": "p", "status": "pass", "resource": "x"}]}})


def test_policy_report_signal_absent() -> None:
    signals = Signals.model_validate({"kubernetes": {"policy_reports": [{"policy": "require-limits", "absent": True}]}})
    assert signals.kubernetes.policy_reports[0].absent is True
    assert signals.kubernetes.policy_reports[0].status is None


def test_policy_report_signal_absent_defaults_to_false() -> None:
    signals = Signals.model_validate(
        {"kubernetes": {"policy_reports": [{"policy": "require-limits", "status": "fail"}]}}
    )
    assert signals.kubernetes.policy_reports[0].absent is False


def test_policy_report_signal_absent_forbids_status() -> None:
    with pytest.raises(ValidationError, match="must not be set when 'absent' is true"):
        Signals.model_validate({"kubernetes": {"policy_reports": [{"policy": "p", "absent": True, "status": "fail"}]}})


def test_policy_report_signal_requires_status_unless_absent() -> None:
    with pytest.raises(ValidationError, match="required unless 'absent' is true"):
        Signals.model_validate({"kubernetes": {"policy_reports": [{"policy": "p"}]}})


def test_active_fault_valid() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Crashing Init Container",
        description="Workload fails due to init container exit 1",
        expectation="Pod stays in CrashLoopBackOff",
        platform=ITBenchPlatform.Kubernetes,
        signals=_crash_looping_signals(),
        tags=[Tags.Deployment],
        targets=[TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload)],
    )
    assert fault.id == "crashing-init-container"
    assert fault.status is None
    assert fault.resources == []


def test_retired_fault_can_omit_signals_tags_targets() -> None:
    retired_status = Status(retired=RetiredStatus(version="1.4.0", reason="Replaced by new fault"))
    fault = ITBenchLibraryFaultEntry(
        name="Old Retired Fault",
        description="Deprecated fault",
        expectation="None",
        platform=ITBenchPlatform.Kubernetes,
        status=retired_status,
    )
    assert fault.id == "old-retired-fault"
    assert fault.alert_names == []
    assert fault.tags == []
    assert fault.targets == []


def test_converted_fault_status() -> None:
    converted_status = Status(
        converted=ConvertedStatus(
            id="restart-kubernetes-workload",
            version="1.3.0",
        )
    )
    fault = ITBenchLibraryFaultEntry(
        name="Converted Fault",
        description="Converted fault",
        expectation="None",
        platform=ITBenchPlatform.Kubernetes,
        signals=_crash_looping_signals(),
        tags=[Tags.Deployment],
        targets=[TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload)],
        status=converted_status,
    )
    assert fault.status is not None
    assert fault.status.converted is not None
    assert fault.status.converted.id == "restart-kubernetes-workload"


def test_fault_without_status_is_active() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Plain Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        signals=_crash_looping_signals(),
        tags=[Tags.Deployment],
        targets=[TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload)],
    )

    assert not fault.is_retired
    assert not fault.is_converted
    assert not fault.is_inactive
    assert fault.retired_reason is None


def test_retired_fault_status_properties() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Old Retired Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        status=Status(retired=RetiredStatus(version="1.4.0", reason="Replaced by new fault")),
    )

    assert fault.is_retired
    assert not fault.is_converted
    assert fault.is_inactive
    assert fault.retired_reason == "Replaced by new fault"


def test_retired_fault_without_reason_has_no_retired_reason() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Old Retired Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        status=Status(retired=RetiredStatus(version="1.4.0")),
    )

    assert fault.is_retired
    assert fault.retired_reason is None


def test_converted_fault_status_properties() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Converted Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        signals=_crash_looping_signals(),
        tags=[Tags.Deployment],
        targets=[TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload)],
        status=Status(converted=ConvertedStatus(id="restart-kubernetes-workload", version="1.3.0")),
    )

    assert not fault.is_retired
    assert fault.is_converted
    assert fault.is_inactive
    assert fault.retired_reason is None


def test_status_properties_are_not_serialised() -> None:
    fault = next(iter(fault_library.values()))

    dumped = fault.model_dump(mode="json")

    assert not {"is_retired", "is_converted", "is_inactive", "retired_reason"} & dumped.keys()
