"""Usage statistics of the ITBench library, derived from the scenarios that reference its entries."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from itbench.library.scenario import ITBenchScenario
from itbench.models.entries.application import ITBenchLibraryApplicationEntry
from itbench.models.entries.fault import ITBenchLibraryFaultEntry
from itbench.models.entries.waiter import ITBenchWaiter


class ITBenchUsageSubject(StrEnum):
    """What the statistics count references to. Domains are the one subject without a library."""

    FAULTS = "faults"
    APPLICATIONS = "applications"
    WAITERS = "waiters"
    DOMAINS = "domains"


_IDS: dict[ITBenchUsageSubject, Callable[[ITBenchScenario], list[str]]] = {
    ITBenchUsageSubject.FAULTS: lambda scenario: scenario.fault_ids,
    ITBenchUsageSubject.APPLICATIONS: lambda scenario: scenario.application_ids,
    ITBenchUsageSubject.WAITERS: lambda scenario: scenario.waiter_ids,
    ITBenchUsageSubject.DOMAINS: lambda scenario: scenario.domains,
}


@dataclass(frozen=True)
class ITBenchUsage:
    """How often one entry is referenced: the total references and the scenarios that make them, in numeric order."""

    uses: int = 0
    scenarios: tuple[int, ...] = ()


class ITBenchLibraryStatistics:
    """How often the scenarios reference each fault, application, waiter and domain.

    The usage is counted once, when the object is built. *faults*, *applications* and *waiters* are the entries that
    exist, so the report can name those that no scenario references.
    """

    def __init__(
        self,
        faults: Mapping[str, ITBenchLibraryFaultEntry],
        applications: Mapping[str, ITBenchLibraryApplicationEntry],
        waiters: Mapping[str, ITBenchWaiter],
        scenarios: Iterable[ITBenchScenario],
    ) -> None:
        scenario_list = list(scenarios)
        self._libraries: dict[ITBenchUsageSubject, Mapping[str, Any]] = {
            ITBenchUsageSubject.FAULTS: faults,
            ITBenchUsageSubject.APPLICATIONS: applications,
            ITBenchUsageSubject.WAITERS: waiters,
        }
        self._inactive_faults = sorted(slug for slug, fault in faults.items() if fault.is_inactive)
        self._scenario_count = len(scenario_list)
        self._usage = {subject: self._count(subject, scenario_list) for subject in ITBenchUsageSubject}

    @staticmethod
    def _count(subject: ITBenchUsageSubject, scenarios: Iterable[ITBenchScenario]) -> dict[str, ITBenchUsage]:
        uses: defaultdict[str, int] = defaultdict(int)
        scenario_ids: defaultdict[str, set[int]] = defaultdict(set)
        for scenario in scenarios:
            for item_id in _IDS[subject](scenario):
                uses[item_id] += 1
                scenario_ids[item_id].add(scenario.id)
        return {item_id: ITBenchUsage(count, tuple(sorted(scenario_ids[item_id]))) for item_id, count in uses.items()}

    @staticmethod
    def _rows(usage: Mapping[str, ITBenchUsage]) -> dict[str, dict[str, Any]]:
        return {
            item_id: {"uses": entry.uses, "scenarios": list(entry.scenarios)}
            for item_id, entry in sorted(usage.items())
        }

    def usage(self, subject: ITBenchUsageSubject) -> Mapping[str, ITBenchUsage]:
        """The usage of every *subject* that at least one scenario references, keyed by id."""
        return self._usage[subject]

    def report(self) -> dict[str, Any]:
        """The full report: ``totals``, ``unused``, ``inactive``, one section for each subject, and ``domains``.

        ``unused`` lists the entries no scenario references. Faults that are retired or converted are expected to have
        no usage, so they are listed under ``inactive`` instead.
        """
        report: dict[str, Any] = {
            "totals": {"scenarios": self._scenario_count},
            "unused": {},
            "inactive": {"faults": list(self._inactive_faults)},
        }
        for subject, library in self._libraries.items():
            expected_unused = set(self._inactive_faults) if subject is ITBenchUsageSubject.FAULTS else set()
            usage = self._usage[subject]
            report["totals"][subject.value] = len(library)
            report["unused"][subject.value] = sorted(set(library) - set(usage) - expected_unused)
            report[subject.value] = self._rows(usage)

        report[ITBenchUsageSubject.DOMAINS.value] = self._rows(self._usage[ITBenchUsageSubject.DOMAINS])
        return report
