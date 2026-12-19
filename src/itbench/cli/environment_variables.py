"""The variables that ``manage_environment.yaml`` takes, from a scenario or from the interactive wizards."""

import sys

from collections.abc import Mapping, Sequence
from typing import Any

import questionary

from itbench.cli.prompt import ask
from itbench.cli.render import console
from itbench.library.application import application_library
from itbench.library.scenario import ITBenchScenario, ITBenchScenarioLibrary, scenario_library
from itbench.models.entries.application import ITBenchLibraryApplicationEntry
from itbench.repository import ITBenchRepository, repository

_TOOL_CHOICES = (
    ("Governance", "tools_governance_enabled"),
    ("Observability", "tools_observability_enabled"),
    ("Service Mesh", "tools_service_mesh_enabled"),
)
_TOOLS_VARS = [var for _, var in _TOOL_CHOICES]


class ITBenchEnvironmentVariables:
    """The extra variables of ``manage_environment.yaml``.

    The tool and application variables come from the extra variables of a scenario, or, without a scenario, from the
    defaults of the Ansible roles through two wizards. Which of them, and which management switches are on, depends on
    the *steps* that are deployed.
    """

    def __init__(
        self,
        repository: ITBenchRepository,
        applications: Mapping[str, ITBenchLibraryApplicationEntry],
        scenarios: ITBenchScenarioLibrary,
    ) -> None:
        self._repository = repository
        self._applications = applications
        self._scenarios = scenarios

    def _from_scenario(self, scenario: ITBenchScenario, steps: Sequence[str]) -> dict[str, Any]:
        """The tool variables of a scenario, and its application and agent variables when those steps are deployed.

        The application variables are the settings of its applications, with the extra variables of the scenario on top.
        """
        variables = scenario.extra_variables()
        selected = {k: v for k, v in variables.items() if k in _TOOLS_VARS}
        if "applications" in steps:
            selected.update(
                {
                    k: v
                    for k, v in self._scenarios.application_variables(scenario).items()
                    if k.startswith("applications_")
                }
            )
        if "agents" in steps:
            selected.update({k: v for k, v in variables.items() if k.startswith("agents_")})
        return selected

    def _application_defaults(self) -> dict[str, Any]:
        """The default variables of the applications: those of the role, with the settings of the library on top."""
        defaults = self._repository.read_applications_defaults()
        for application in self._applications.values():
            defaults.update(application.settings.variables(application.id))
        return defaults

    def _application_choices(self) -> list[tuple[str, str]]:
        """Return (name, ansible_var_slug) for all applications of the library."""
        return [
            (app.name, app.id.replace("-", "_")) for app in sorted(self._applications.values(), key=lambda a: a.name)
        ]

    def _tools_from_wizard(self) -> dict[str, Any]:
        """Interactively build the tool variables via a checkbox prompt."""
        defaults = self._repository.read_tools_defaults()
        if not sys.stdin.isatty():
            return dict(defaults)

        choices = [
            questionary.Choice(title, value=var, checked=defaults.get(var, False)) for title, var in _TOOL_CHOICES
        ]
        selected = ask(questionary.checkbox("Select tools to deploy:", choices=choices))

        extra_vars = dict(defaults)
        for var in _TOOLS_VARS:
            extra_vars[var] = var in selected
        return extra_vars

    def _applications_from_wizard(self) -> dict[str, Any]:
        """Interactively build the application variables via a selection checkbox followed by per-application forms."""
        defaults = self._application_defaults()
        if not sys.stdin.isatty():
            return dict(defaults)

        app_choices = self._application_choices()
        choices = [
            questionary.Choice(title, value=slug, checked=defaults.get(f"applications_{slug}_enabled", False))
            for title, slug in app_choices
        ]
        selected = ask(questionary.checkbox("Select applications to deploy:", choices=choices))

        extra_vars = dict(defaults)
        for _, slug in app_choices:
            extra_vars[f"applications_{slug}_enabled"] = slug in selected

        if "opentelemetry_demo" in selected:
            console.print("\n[dim]Configure OpenTelemetry Demo:[/dim]")
            otel_answers = ask(
                questionary.form(
                    autoscaling=questionary.confirm(
                        "  Enable Kubernetes autoscaling for OpenTelemetry Demo?",
                        default=defaults.get("applications_opentelemetry_demo_kubernetes_autoscaling_enabled", False),
                    ),
                    browser=questionary.confirm(
                        "  Enable browser traffic in load generator?",
                        default=defaults.get("applications_opentelemetry_demo_load_generator_browser_enabled", False),
                    ),
                    users=questionary.text(
                        "  Load generator users:",
                        default=str(defaults.get("applications_opentelemetry_demo_load_generator_users", 50)),
                    ),
                    spawn_rate=questionary.text(
                        "  Load generator spawn rate:",
                        default=str(defaults.get("applications_opentelemetry_demo_load_generator_spawn_rate", 5)),
                    ),
                )
            )
            extra_vars["applications_opentelemetry_demo_kubernetes_autoscaling_enabled"] = bool(
                otel_answers.get("autoscaling")
            )
            extra_vars["applications_opentelemetry_demo_load_generator_browser_enabled"] = bool(
                otel_answers.get("browser")
            )
            extra_vars["applications_opentelemetry_demo_load_generator_users"] = int(otel_answers.get("users", 50))
            extra_vars["applications_opentelemetry_demo_load_generator_spawn_rate"] = int(
                otel_answers.get("spawn_rate", 5)
            )

        return extra_vars

    def build(self, steps: Sequence[str], scenario: ITBenchScenario | None = None) -> dict[str, Any]:
        """The variables for deploying *steps*, from *scenario* or, when there is none, from the wizards."""
        if scenario is not None:
            variables = self._from_scenario(scenario, steps)
        else:
            variables = self._tools_from_wizard()
            if "applications" in steps:
                variables.update(self._applications_from_wizard())

        return {
            **variables,
            "environment_tool_management_enabled": True,
            "environment_application_management_enabled": "applications" in steps,
            "environment_agent_management_enabled": "agents" in steps,
            "environment_recorder_management_enabled": "recorders" in steps,
        }


environment_variables = ITBenchEnvironmentVariables(repository, application_library, scenario_library)
