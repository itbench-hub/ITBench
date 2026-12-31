"""Integration tests: the Prometheus alerts that the faults of a scenario declare fire on a full environment.

Each test deploys the scenario, injects its faults, and waits until every declared alert has a firing instance that
was not there before the injection. Other alerts that fire are printed and do not fail the test.

Select scenarios with ``--scenario 31`` (repeatable); the scenarios with a test are listed in ``conftest.py``.
"""

import subprocess

from types import TracebackType
from typing import Self

import pytest

from itbench.library.fault import fault_library
from itbench.library.scenario import scenario_library

from .prometheus import ALERT_BUDGET, AlertPoll, PortForward, PrometheusClient

pytestmark = pytest.mark.integration

PROMETHEUS_NAMESPACE = "itbench-observability"
PROMETHEUS_POD = "pod/prometheus-kube-prometheus-stack-prometheus-0"
PROMETHEUS_PORT = 9090


class ITBenchCLI:
    """The ``itbench`` command, run against one cluster."""

    def __init__(self, kubeconfig: str) -> None:
        self._kubeconfig = kubeconfig

    def run(self, *arguments: str) -> None:
        """Run ``itbench`` with the arguments and fail the test when it exits with an error."""
        result = subprocess.run(
            ["uv", "run", "itbench", *arguments, "--kubeconfig", self._kubeconfig],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"itbench {' '.join(arguments)} failed: {result.stderr}\n{result.stdout}"


class DeployedScenario:
    """A scenario deployed on the cluster for as long as the context is. It is undeployed on exit."""

    def __init__(self, cli: ITBenchCLI, scenario_id: int) -> None:
        self._cli = cli
        self._scenario_id = str(scenario_id)

    def __enter__(self) -> Self:
        self._cli.run("deploy", "environment", "--scenario", self._scenario_id)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._cli.run("undeploy", "environment", "--yes")

    def inject_faults(self) -> None:
        self._cli.run("inject", "faults", "--scenario", self._scenario_id)

    def remove_faults(self) -> None:
        self._cli.run("remove", "faults")


def declared_alerts(scenario_id: int) -> list[str]:
    """The names of the alerts that the faults of the scenario declare, sorted and without repeats."""
    fault_ids = scenario_library.get(scenario_id).fault_ids
    return sorted({name for fault_id in fault_ids for name in fault_library[fault_id].alert_names})


def test_declared_alerts_fire(scenario_id: int, kubeconfig: str) -> None:
    """Every alert declared by the faults of the scenario fires after the injection."""
    names = declared_alerts(scenario_id)
    assert names, f"scenario {scenario_id} declares no alerts"

    with (
        DeployedScenario(ITBenchCLI(kubeconfig), scenario_id) as scenario,
        PortForward(kubeconfig, PROMETHEUS_NAMESPACE, PROMETHEUS_POD, PROMETHEUS_PORT) as forward,
    ):
        prometheus = PrometheusClient(forward.url)
        baseline = prometheus.alerts()
        scenario.inject_faults()
        try:
            firing = AlertPoll(prometheus).wait(names, baseline, ALERT_BUDGET.timeout(names))
        finally:
            scenario.remove_faults()

    extra = sorted(str(alert) for alert in firing - baseline if alert.name not in names)
    print(f"Declared alerts fired: {', '.join(names)}")
    print(f"Other alerts that fired: {', '.join(extra) or 'none'}")
