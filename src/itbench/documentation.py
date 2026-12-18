"""The Markdown documentation of the ITBench library."""

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from itbench.library.application import application_library
from itbench.library.fault import fault_library
from itbench.library.scenario import ITBenchScenarioLibrary, scenario_library
from itbench.library.waiter import waiter_collection
from itbench.models.entries.application import ITBenchLibraryApplicationEntry
from itbench.models.entries.fault import ITBenchLibraryFaultEntry
from itbench.models.entries.waiter import ITBenchWaiter
from itbench.repository import ITBenchRepository, repository


class ITBenchDocumentation:
    """The Markdown pages that describe the library, written to ``documentation/library`` of the repository.

    The directory is resolved on every access. :meth:`generate` writes one page each for the applications, faults,
    waiters and scenarios.
    """

    def __init__(
        self,
        repository: ITBenchRepository,
        faults: Mapping[str, ITBenchLibraryFaultEntry],
        applications: Mapping[str, ITBenchLibraryApplicationEntry],
        waiters: Mapping[str, ITBenchWaiter],
        scenarios: ITBenchScenarioLibrary,
    ) -> None:
        self._repository = repository
        self._faults = faults
        self._applications = applications
        self._waiters = waiters
        self._scenarios = scenarios

    @staticmethod
    def _table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
        """Render a Markdown table: a header row, a separator row, then one line per row."""
        return [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("-" * len(header) for header in headers) + " |",
            *("| " + " | ".join(row) + " |" for row in rows),
        ]

    @staticmethod
    def _page(
        title: str,
        introduction: str,
        table: list[str],
        usage: list[str],
        *,
        usage_language: str = "yaml",
        snippet: list[str] | None = None,
    ) -> list[str]:
        """The lines of a page: title, introduction, table, usage and, if given, a scenario YAML snippet."""
        lines = [
            f"# {title}",
            "",
            introduction,
            "",
            *table,
            "",
            "## Usage",
            "",
            f"```{usage_language}",
            *usage,
            "```",
            "",
        ]
        if snippet is not None:
            lines += ["### Scenario YAML snippet", "", "```yaml", *snippet, "```", ""]
        return lines

    @property
    def directory(self) -> Path:
        """Directory the pages are written to. It may not exist."""
        return self._repository.documentation

    def _applications_page(self) -> list[str]:
        table = self._table(
            ["Slug", "Name", "Platforms", "Description", "Repository"],
            (
                [
                    f"`{slug}`",
                    entry.name,
                    ", ".join(entry.platforms),
                    entry.description,
                    f"[{entry.repository}]({entry.repository})",
                ]
                for slug, entry in self._applications.items()
            ),
        )
        return self._page(
            "Applications",
            "All benchmark applications available in ITBench.",
            table,
            ["# itbench explain application <slug>", "# itbench list applications"],
        )

    def _faults_page(self) -> list[str]:
        table = self._table(
            ["Slug", "Name", "Platform", "Tags", "Alerts", "Description"],
            (
                [
                    f"`{slug}`",
                    fault.name,
                    fault.platform,
                    ", ".join(fault.tags),
                    ", ".join(fault.alert_names),
                    fault.description,
                ]
                for slug, fault in sorted(self._faults.items())
            ),
        )
        return self._page(
            "Faults",
            "All benchmark faults available in ITBench.",
            table,
            [
                "# itbench explain fault <slug>",
                "# itbench list faults --tag Networking",
                "# itbench list faults --platform Kubernetes",
            ],
            snippet=[
                "environment:",
                "  applications:",
                "    - id: <application-slug>",
                "  domains:",
                "    - sre",
                "faults:",
                "  - injections:",
                "      - id: <fault-slug>",
                "        targets:",
                "          - kubernetes:",
                "              apiVersion: apps/v1",
                "              kind: Deployment",
                "              name: <workload-name>",
                "              namespace: <namespace>",
            ],
        )

    def _waiters_page(self) -> list[str]:
        table = self._table(
            ["ID", "Name", "Platforms", "Description"],
            (
                [f"`{waiter_id}`", entry.name, ", ".join(entry.platforms), entry.description]
                for waiter_id, entry in self._waiters.items()
            ),
        )
        return self._page(
            "Waiters",
            "Built-in waiter primitives used in scenario `waitFor` blocks.",
            table,
            ["# itbench explain waiter <id>", "# itbench list waiters"],
            snippet=[
                "faults:",
                "  - waitFor:",
                "      postInjection:",
                "        - id: restart-kubernetes-workload",
                "          workload:",
                "            apiVersion: apps/v1",
                "            kind: Deployment",
                "            name: <workload-name>",
                "            namespace: <namespace>",
            ],
        )

    def _scenarios_page(self) -> list[str]:
        summaries = [scenario.summary() for scenario in self._scenarios.scenarios()]
        table = self._table(
            ["ID", "Domains", "Applications", "Faults"],
            (
                [s["id"], ", ".join(s["domains"]), ", ".join(s["applications"]), ", ".join(s["faults"])]
                for s in summaries
            ),
        )
        return self._page(
            "Scenarios",
            "All benchmark scenarios available in ITBench.",
            table,
            ["itbench deploy environment --scenario <id>", "itbench list scenarios"],
            usage_language="bash",
        )

    def generate(self) -> list[tuple[str, Path]]:
        """Write every page, and return what each one is and where it was written."""
        pages = [
            ("applications", self._applications_page),
            ("faults", self._faults_page),
            ("waiters", self._waiters_page),
            ("scenarios", self._scenarios_page),
        ]
        written: list[tuple[str, Path]] = []
        for name, build in pages:
            path = self.directory / f"{name}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(build()), encoding="utf-8")
            written.append((f"Generated {name} documentation", path))
        return written


documentation = ITBenchDocumentation(
    repository, fault_library, application_library, waiter_collection, scenario_library
)
