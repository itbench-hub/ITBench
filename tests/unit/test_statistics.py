"""Tests for the library usage statistics."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from itbench.library.scenario import ITBenchScenario
from itbench.models.entries.scenario import ITBenchLibraryScenarioEntry
from itbench.statistics import ITBenchLibraryStatistics, ITBenchUsage, ITBenchUsageSubject


def _scenario(scenario_id: int, environment: dict[str, Any], faults: list[dict[str, Any]]) -> ITBenchScenario:
    entry = ITBenchLibraryScenarioEntry.model_validate({"environment": environment, "faults": faults})
    return ITBenchScenario(scenario_id, Path(str(scenario_id)), entry)


def _faults(*active: str, inactive: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        **{slug: SimpleNamespace(is_inactive=False) for slug in active},
        **{slug: SimpleNamespace(is_inactive=True) for slug in inactive},
    }


_SCENARIOS = [
    _scenario(
        2,
        {"applications": [{"id": "app-a"}], "domains": ["sre", "finops"]},
        [
            {"injections": [{"id": "fault-a"}, {"id": "fault-b"}]},
            {
                "injections": [{"id": "fault-a"}],
                "waitFor": {"preInjection": [{"id": "pause-execution"}], "postInjection": [{"id": "pause-execution"}]},
            },
        ],
    ),
    _scenario(10, {"applications": [{"id": "app-a"}, {"id": "app-x"}], "domains": ["sre"]}, []),
]


def _statistics(
    faults: dict[str, Any] | None = None,
    applications: dict[str, Any] | None = None,
    waiters: dict[str, Any] | None = None,
) -> ITBenchLibraryStatistics:
    return ITBenchLibraryStatistics(faults or {}, applications or {}, waiters or {}, _SCENARIOS)


def test_uses_count_every_reference_but_scenarios_are_unique() -> None:
    usage = _statistics().usage(ITBenchUsageSubject.FAULTS)

    assert usage["fault-a"] == ITBenchUsage(uses=2, scenarios=(2,))
    assert usage["fault-b"] == ITBenchUsage(uses=1, scenarios=(2,))


def test_waiters_count_both_phases() -> None:
    usage = _statistics().usage(ITBenchUsageSubject.WAITERS)

    assert usage["pause-execution"] == ITBenchUsage(uses=2, scenarios=(2,))


def test_applications_and_domains() -> None:
    statistics = _statistics()

    assert statistics.usage(ITBenchUsageSubject.APPLICATIONS)["app-a"].scenarios == (2, 10)
    assert statistics.usage(ITBenchUsageSubject.DOMAINS)["sre"].uses == 2
    assert statistics.usage(ITBenchUsageSubject.DOMAINS)["finops"].uses == 1


def test_scenario_without_references_has_no_usage() -> None:
    scenarios = [_scenario(1, {}, [{"injections": [{"id": "fault-a"}]}])]

    statistics = ITBenchLibraryStatistics({}, {}, {}, scenarios)

    for subject in (ITBenchUsageSubject.APPLICATIONS, ITBenchUsageSubject.WAITERS, ITBenchUsageSubject.DOMAINS):
        assert statistics.usage(subject) == {}


def test_usage_orders_scenarios_numerically() -> None:
    scenarios = [_scenario(10, {"domains": ["sre"]}, []), _scenario(2, {"domains": ["sre"]}, [])]

    usage = ITBenchLibraryStatistics({}, {}, {}, scenarios).usage(ITBenchUsageSubject.DOMAINS)

    assert usage["sre"].scenarios == (2, 10)


def test_usage_accepts_any_iterable_of_scenarios() -> None:
    statistics = ITBenchLibraryStatistics({}, {}, {}, iter(_SCENARIOS))

    assert statistics.report()["totals"]["scenarios"] == 2
    assert statistics.usage(ITBenchUsageSubject.FAULTS)["fault-a"].uses == 2


def test_report_lists_usage_and_unused_entries() -> None:
    report = _statistics(
        faults=_faults("fault-a", "fault-b", "fault-unused"),
        applications={"app-a": object(), "app-x": object()},
        waiters={"pause-execution": object()},
    ).report()

    assert report["totals"] == {"scenarios": 2, "faults": 3, "applications": 2, "waiters": 1}
    assert report["faults"] == {
        "fault-a": {"uses": 2, "scenarios": [2]},
        "fault-b": {"uses": 1, "scenarios": [2]},
    }
    assert report["applications"]["app-a"] == {"uses": 2, "scenarios": [2, 10]}
    assert report["unused"] == {"faults": ["fault-unused"], "applications": [], "waiters": []}
    assert report["inactive"] == {"faults": []}
    assert report["domains"]["sre"] == {"uses": 2, "scenarios": [2, 10]}


def test_report_has_no_unknown_section() -> None:
    assert set(_statistics().report()) == {
        "totals",
        "unused",
        "inactive",
        "faults",
        "applications",
        "waiters",
        "domains",
    }


def test_report_sorts_ids() -> None:
    report = _statistics().report()

    assert list(report["applications"]) == ["app-a", "app-x"]
    assert list(report["domains"]) == ["finops", "sre"]


def test_report_lists_inactive_faults_separately_from_unused() -> None:
    report = _statistics(faults=_faults("fault-a", "fault-unused", inactive=("fault-retired",))).report()

    assert report["inactive"]["faults"] == ["fault-retired"]
    assert report["unused"]["faults"] == ["fault-unused"]
    assert report["totals"]["faults"] == 3


def test_report_inactive_fault_still_reports_usage_if_referenced() -> None:
    report = _statistics(faults=_faults(inactive=("fault-a",))).report()

    assert report["faults"]["fault-a"]["uses"] == 2
    assert report["unused"]["faults"] == []


@pytest.mark.parametrize("subject", list(ITBenchUsageSubject))
def test_subject_values_are_the_report_keys(subject: ITBenchUsageSubject) -> None:
    assert subject.value in _statistics().report()
