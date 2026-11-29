"""Tests for running one action per cluster in a bounded thread pool, and for the report."""

import logging
import threading

import pytest

from itbench_kops import fleet
from itbench_kops.deployment import ClusterRole, ClusterSpec, Deployment
from itbench_kops.errors import KOpsError
from itbench_kops.fleet import Failure


def test_one_failure_does_not_stop_the_others(deployment: Deployment) -> None:
    specs = deployment.cluster_specs()
    done: list[str] = []

    def action(spec: ClusterSpec) -> None:
        if spec.role == ClusterRole.ORCHESTRATOR:
            raise KOpsError("boom")
        done.append(spec.name)

    failures = fleet.run(specs, action, parallelism=2)

    assert failures == [Failure("itbench-dev-stack-orchestrator-aws.k8s.local", "boom")]
    assert sorted(done) == sorted(spec.name for spec in specs[1:])


def test_unexpected_errors_keep_their_type_in_the_report(deployment: Deployment) -> None:
    def action(spec: ClusterSpec) -> None:
        raise ValueError("odd")

    failures = fleet.run(deployment.cluster_specs()[:1], action, parallelism=1)

    assert failures[0].error == "ValueError: odd"


def test_an_unexpected_error_is_logged_with_its_traceback(
    deployment: Deployment, caplog: pytest.LogCaptureFixture
) -> None:
    def action(spec: ClusterSpec) -> None:
        raise ValueError("odd")

    with caplog.at_level(logging.ERROR):
        fleet.run(deployment.cluster_specs()[:1], action, parallelism=1)

    assert [record.exc_info[0] for record in caplog.records if record.exc_info] == [ValueError]


def test_an_expected_error_is_logged_without_a_traceback(
    deployment: Deployment, caplog: pytest.LogCaptureFixture
) -> None:
    def action(spec: ClusterSpec) -> None:
        raise KOpsError("boom")

    with caplog.at_level(logging.ERROR):
        fleet.run(deployment.cluster_specs()[:1], action, parallelism=1)

    assert caplog.records
    assert not any(record.exc_info for record in caplog.records)


def test_parallelism_bounds_concurrent_actions(deployment: Deployment) -> None:
    specs = deployment.cluster_specs()
    lock = threading.Lock()
    running = 0
    peak = 0

    def action(spec: ClusterSpec) -> None:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        threading.Event().wait(0.05)
        with lock:
            running -= 1

    fleet.run(specs, action, parallelism=2)

    assert peak <= 2


def test_every_cluster_is_visited_once(deployment: Deployment) -> None:
    specs = deployment.cluster_specs()
    seen: list[str] = []

    fleet.run(specs, lambda spec: seen.append(spec.name), parallelism=5)

    assert sorted(seen) == sorted(spec.name for spec in specs)


@pytest.mark.parametrize("parallelism", [1, 100])
def test_extreme_parallelism_values_work(deployment: Deployment, parallelism: int) -> None:
    assert fleet.run(deployment.cluster_specs(), lambda spec: None, parallelism=parallelism) == []


def test_no_clusters_is_not_an_error() -> None:
    assert fleet.run([], lambda spec: None, parallelism=5) == []


def test_a_clean_report_exits_zero(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        assert fleet.report([], 3, "created") == 0

    assert "All 3 cluster(s) created." in caplog.text


def test_a_failure_report_exits_one_and_lists_every_failure(caplog: pytest.LogCaptureFixture) -> None:
    failures = [Failure("b", "second"), Failure("a", "first")]

    with caplog.at_level(logging.ERROR):
        assert fleet.report(failures, 3, "created") == 1

    assert "2 of 3 cluster(s) failed" in caplog.text
    assert caplog.text.index("- a") < caplog.text.index("- b")
