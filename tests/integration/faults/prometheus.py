"""Reach Prometheus through a port-forward and wait for the alerts a fault declares to fire.

Prometheus listens on the pod loopback only, so a port-forward to the pod reaches it without a token, as the
getting-started document does.

Each class has one job: :class:`PortForward` owns the ``kubectl`` process, :class:`PrometheusClient` reads the alerts,
:class:`AlertPoll` polls an :class:`AlertSource` until the declared alerts fire, and :class:`AlertBudget` says how
long that may take.
"""

import json
import re
import subprocess
import time
import urllib.request

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Protocol, Self

from itbench.models.entries.fault import PrometheusAlertNames


@dataclass(frozen=True)
class Alert:
    """One firing instance of an alert rule: its name and its labels other than the name."""

    name: str
    labels: tuple[tuple[str, str], ...]

    @classmethod
    def from_api(cls, entry: Mapping[str, Any]) -> Self:
        """Build the alert from one item of the ``data.alerts`` list of ``/api/v1/alerts``."""
        labels = entry["labels"]
        return cls(
            name=labels["alertname"],
            labels=tuple(sorted((key, value) for key, value in labels.items() if key != "alertname")),
        )

    def __str__(self) -> str:
        return f"{self.name}{{{', '.join(f'{key}={value}' for key, value in self.labels)}}}"


class AlertsNotFiringError(AssertionError):
    """Declared alerts did not reach ``firing`` within the time allowed."""


class AlertSource(Protocol):
    """Anything that can tell which alerts are firing now."""

    def alerts(self) -> frozenset[Alert]: ...


@dataclass(frozen=True)
class AlertBudget:
    """Minutes to wait for each alert after the injection.

    A budget is the ``for`` of the rule, plus the evaluation and scrape intervals, plus the time the fault needs to show
    its symptom. The longest budget of the declared alerts is the time a test waits.
    """

    minutes: Mapping[PrometheusAlertNames, int]

    def timeout(self, names: list[str]) -> float:
        """Seconds to wait for the declared alerts."""
        return max(self.minutes[PrometheusAlertNames(name)] for name in names) * 60.0


ALERT_BUDGET = AlertBudget(
    {
        PrometheusAlertNames.HighRequestErrorRate: 10,
        PrometheusAlertNames.HighRequestLatency: 10,
        PrometheusAlertNames.KubeContainerWaiting: 10,
        PrometheusAlertNames.KubeDeploymentReplicasMismatch: 30,
        PrometheusAlertNames.KubeDeploymentRolloutStuck: 17,
        PrometheusAlertNames.KubeHpaMaxedOut: 15,
        PrometheusAlertNames.KubePodCrashLooping: 12,
        PrometheusAlertNames.KubePodNotReady: 10,
        PrometheusAlertNames.NoRequestsReceived: 15,
    }
)


class PortForward:
    """A ``kubectl port-forward`` to one port of a cluster object, open for as long as the context is.

    *target* is what kubectl takes, such as ``pod/name``. The local port is chosen by kubectl and is read from its
    first line of output.
    """

    def __init__(self, kubeconfig: str, namespace: str, target: str, port: int) -> None:
        kubectl = ["kubectl", "--kubeconfig", kubeconfig, "--namespace", namespace]
        self._command = [*kubectl, "port-forward", target, f":{port}"]
        self._process: subprocess.Popen[str] | None = None
        self._local_port: int | None = None

    @property
    def url(self) -> str:
        """The ``http`` address of the forwarded port. It exists only inside the context."""
        if self._local_port is None:
            message = "The port-forward is not open"
            raise RuntimeError(message)
        return f"http://127.0.0.1:{self._local_port}"

    def __enter__(self) -> Self:
        process = subprocess.Popen(self._command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self._process = process
        first_line = process.stdout.readline() if process.stdout else ""
        match = re.search(r"Forwarding from 127\.0\.0\.1:(\d+)", first_line)
        if match is None:
            self.__exit__(None, None, None)
            message = f"kubectl port-forward did not report a local port: {first_line!r}"
            raise RuntimeError(message)
        self._local_port = int(match.group(1))
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._process is not None:
            self._process.terminate()
            self._process.wait(timeout=30)
        self._process = None
        self._local_port = None


class PrometheusClient:
    """The HTTP API of one Prometheus."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def alerts(self) -> frozenset[Alert]:
        """The alerts in the ``firing`` state now. Pending ones are left out."""
        with urllib.request.urlopen(f"{self._base_url}/api/v1/alerts", timeout=30) as response:
            payload = json.load(response)
        return frozenset(Alert.from_api(entry) for entry in payload["data"]["alerts"] if entry["state"] == "firing")


class AlertPoll:
    """Polls an :class:`AlertSource` until every declared alert has a new firing instance.

    *sleep* and *clock* are parameters so that a test can run without waiting.
    """

    def __init__(
        self,
        source: AlertSource,
        interval: float = 15.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._interval = interval
        self._sleep = sleep
        self._clock = clock

    def wait(self, names: list[str], baseline: frozenset[Alert], timeout: float) -> frozenset[Alert]:
        """Wait until each declared name has a firing instance that is not in *baseline*. Returns what is firing then.

        Raises :class:`AlertsNotFiringError`, naming the alerts still missing and every alert firing, when *timeout*
        seconds pass first.
        """
        deadline = self._clock() + timeout
        while True:
            current = self._source.alerts()
            fired = {alert.name for alert in current - baseline}
            missing = [name for name in dict.fromkeys(names) if name not in fired]
            if not missing:
                return current
            if self._clock() >= deadline:
                firing = ", ".join(sorted(str(alert) for alert in current)) or "none"
                message = f"Alerts not firing after {timeout:.0f}s: {', '.join(missing)}. Firing alerts: {firing}"
                raise AlertsNotFiringError(message)
            self._sleep(self._interval)
