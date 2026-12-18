"""Tests for the scenario entry model."""

from itbench.models.entries.domain import ITBenchDomain
from itbench.models.entries.scenario import (
    Application,
    Environment,
    Fault,
    FaultInjection,
    FaultTarget,
    FaultWaiters,
    ITBenchLibraryScenarioEntry,
)
from itbench.models.entries.waiter import WaiterPauseExecution
from itbench.models.kubernetes import KubernetesWorkload


def test_scenario_valid() -> None:
    first_app_id = "opentelemetry-demo"
    first_fault_id = "scaled-to-zero-kubernetes-workload"

    scenario = ITBenchLibraryScenarioEntry(
        environment=Environment(
            applications=[
                Application(id=first_app_id, enabled=True),
            ],
            domains=[ITBenchDomain.SiteReliabilityEngineering],
        ),
        faults=[
            Fault(
                injections=[
                    FaultInjection(
                        id=first_fault_id,
                        targets=[
                            FaultTarget(
                                kubernetes=KubernetesWorkload(
                                    kind="Deployment",
                                    name="target-app",
                                    namespace="default",
                                )
                            )
                        ],
                    )
                ],
                wait_for=FaultWaiters(
                    pre_injection=[
                        WaiterPauseExecution(
                            description="Pre-pause",
                            name="Pause",
                            seconds=10,
                        )
                    ]
                ),
            )
        ],
    )
    assert len(scenario.environment.applications) == 1
    assert scenario.environment.applications[0].id == first_app_id
    assert len(scenario.faults) == 1
    assert scenario.faults[0].injections[0].id == first_fault_id


def test_scenario_does_not_check_ids_against_the_libraries() -> None:
    assert Application(id="no-such-application").id == "no-such-application"
    assert FaultInjection(id="no-such-fault").id == "no-such-fault"
