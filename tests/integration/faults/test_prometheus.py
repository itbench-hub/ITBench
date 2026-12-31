"""Unit tests of the Prometheus helpers of the alert integration tests. They need no cluster."""

import pytest

from itbench.models.entries.fault import PrometheusAlertNames

from .prometheus import ALERT_BUDGET, Alert, AlertPoll, AlertsNotFiringError, PortForward


class FakeAlertSource:
    """Returns the snapshots in order, then the last one again, instead of asking a cluster."""

    def __init__(self, *snapshots: frozenset[Alert]) -> None:
        self._snapshots = snapshots
        self.calls = 0

    def alerts(self) -> frozenset[Alert]:
        snapshot = self._snapshots[min(self.calls, len(self._snapshots) - 1)]
        self.calls += 1
        return snapshot


class FakeClock:
    """A clock that only moves when it sleeps."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def alert(name: str, **labels: str) -> Alert:
    return Alert(name=name, labels=tuple(sorted(labels.items())))


def poll(source: FakeAlertSource, clock: FakeClock) -> AlertPoll:
    return AlertPoll(source, interval=15, sleep=clock.sleep, clock=clock)


def test_alert_from_api_drops_the_name_from_the_labels_and_sorts_them() -> None:
    entry = {"labels": {"alertname": "KubePodNotReady", "pod": "b", "namespace": "a"}, "state": "firing"}

    assert Alert.from_api(entry) == alert("KubePodNotReady", namespace="a", pod="b")


def test_alert_str_names_the_labels() -> None:
    assert str(alert("KubePodNotReady", namespace="a", pod="b")) == "KubePodNotReady{namespace=a, pod=b}"


def test_poll_returns_when_every_declared_alert_fires() -> None:
    clock = FakeClock()
    firing = frozenset({alert("KubePodNotReady", pod="a")})
    source = FakeAlertSource(frozenset(), firing)

    result = poll(source, clock).wait(["KubePodNotReady"], frozenset(), timeout=60)

    assert result == firing
    assert source.calls == 2
    assert clock.now == 15


def test_poll_does_not_count_alerts_firing_before_the_injection() -> None:
    before = frozenset({alert("KubePodNotReady", pod="a")})

    with pytest.raises(AlertsNotFiringError, match=r"60s: KubePodNotReady\. Firing alerts: KubePodNotReady\{pod=a\}"):
        poll(FakeAlertSource(before), FakeClock()).wait(["KubePodNotReady"], before, timeout=60)


def test_poll_counts_a_new_instance_of_an_alert_that_was_firing() -> None:
    before = frozenset({alert("KubePodNotReady", pod="a")})
    after = before | {alert("KubePodNotReady", pod="b")}

    assert poll(FakeAlertSource(after), FakeClock()).wait(["KubePodNotReady"], before, timeout=60) == after


def test_poll_fails_unless_all_declared_alerts_fire() -> None:
    source = FakeAlertSource(frozenset({alert("HighRequestErrorRate")}))
    names = ["HighRequestErrorRate", "NoRequestsReceived"]

    with pytest.raises(
        AlertsNotFiringError, match=r"60s: NoRequestsReceived\. Firing alerts: HighRequestErrorRate\{\}"
    ):
        poll(source, FakeClock()).wait(names, frozenset(), timeout=60)


def test_every_declared_alert_name_has_a_time_budget() -> None:
    assert set(ALERT_BUDGET.minutes) == set(PrometheusAlertNames)


def test_budget_timeout_is_the_longest_budget_in_seconds() -> None:
    assert ALERT_BUDGET.timeout(["KubePodNotReady", "KubeHpaMaxedOut"]) == 15 * 60


def test_port_forward_has_no_url_before_it_is_open() -> None:
    with pytest.raises(RuntimeError, match="not open"):
        _ = PortForward("kubeconfig", "namespace", "pod/name", 9090).url
