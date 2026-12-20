"""Tests for the variables of ``manage_environment.yaml``."""

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml

from itbench.cli.environment_variables import ITBenchEnvironmentVariables
from itbench.library.application import application_library
from itbench.library.fault import fault_library
from itbench.library.scenario import ITBenchScenario, ITBenchScenarioLibrary
from itbench.library.targets import targets_library
from itbench.models.entries.scenario import ITBenchLibraryScenarioEntry
from itbench.repository import ITBenchRepository

_STDIN = "itbench.cli.environment_variables.sys.stdin"

# The settings of every application of the library, named as the variables of the ``applications`` role.
_APPLICATION_SETTINGS_OF_THE_LIBRARY = {
    key: value for app_id, app in application_library.items() for key, value in app.settings.variables(app_id).items()
}


@pytest.fixture
def repo(library_root: Path) -> ITBenchRepository:
    """The temporary repository of ``library_root``, which has no role defaults until a test writes some."""
    return ITBenchRepository(library_root)


@pytest.fixture
def variables(repo: ITBenchRepository) -> ITBenchEnvironmentVariables:
    return ITBenchEnvironmentVariables(
        repo, application_library, ITBenchScenarioLibrary(repo, fault_library, application_library, targets_library)
    )


def _write_defaults(
    repo: ITBenchRepository, tools: dict[str, Any] | None = None, applications: dict[str, Any] | None = None
) -> None:
    """Write the role defaults that the wizards read."""
    for directory, defaults in ((repo.tools_defaults, tools), (repo.applications_defaults, applications)):
        if defaults is not None:
            directory.mkdir(parents=True)
            (directory / "main.yaml").write_text(yaml.safe_dump(defaults), encoding="utf-8")


def _scenario(tmp_path: Path, extra_variables: dict[str, Any] | None) -> ITBenchScenario:
    directory = tmp_path / "scenario"
    directory.mkdir()
    if extra_variables is not None:
        (directory / "extra_variables.yaml").write_text(yaml.safe_dump(extra_variables), encoding="utf-8")
    entry = ITBenchLibraryScenarioEntry.model_validate(
        {
            "environment": {"applications": [{"id": "opentelemetry-demo"}], "domains": ["sre"]},
            "faults": [{"injections": [{"id": "scaled-to-zero-kubernetes-workload"}]}],
        }
    )
    return ITBenchScenario(5, directory, entry)


def _management(tools: bool, applications: bool, agents: bool, recorders: bool) -> dict[str, bool]:
    return {
        "environment_tool_management_enabled": tools,
        "environment_application_management_enabled": applications,
        "environment_agent_management_enabled": agents,
        "environment_recorder_management_enabled": recorders,
    }


def test_tools_wizard_checkbox(variables: ITBenchEnvironmentVariables, repo: ITBenchRepository) -> None:
    _write_defaults(
        repo,
        tools={
            "tools_governance_enabled": False,
            "tools_observability_enabled": False,
            "tools_service_mesh_enabled": False,
        },
    )

    with patch(_STDIN) as mock_stdin, patch("questionary.checkbox") as mock_checkbox:
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = ["tools_governance_enabled", "tools_observability_enabled"]

        result = variables._tools_from_wizard()

    assert result["tools_governance_enabled"] is True
    assert result["tools_observability_enabled"] is True
    assert result["tools_service_mesh_enabled"] is False


def test_tools_wizard_preselects_choices_from_role_defaults(
    variables: ITBenchEnvironmentVariables, repo: ITBenchRepository
) -> None:
    _write_defaults(
        repo,
        tools={
            "tools_governance_enabled": True,
            "tools_observability_enabled": False,
            "tools_service_mesh_enabled": True,
        },
    )

    with patch(_STDIN) as mock_stdin, patch("questionary.checkbox") as mock_checkbox:
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = []

        variables._tools_from_wizard()

    choices = mock_checkbox.call_args.kwargs["choices"]
    assert [(c.title, c.value, c.checked) for c in choices] == [
        ("Governance", "tools_governance_enabled", True),
        ("Observability", "tools_observability_enabled", False),
        ("Service Mesh", "tools_service_mesh_enabled", True),
    ]


def test_tools_wizard_non_tty(variables: ITBenchEnvironmentVariables, repo: ITBenchRepository) -> None:
    defaults = {
        "tools_governance_enabled": False,
        "tools_observability_enabled": False,
        "tools_service_mesh_enabled": False,
    }
    _write_defaults(repo, tools=defaults)

    with patch(_STDIN) as mock_stdin, patch("questionary.checkbox") as mock_checkbox:
        mock_stdin.isatty.return_value = False

        result = variables._tools_from_wizard()

    mock_checkbox.assert_not_called()
    assert result == defaults


def test_applications_wizard_preselects_choices_from_role_defaults(
    variables: ITBenchEnvironmentVariables, repo: ITBenchRepository
) -> None:
    _write_defaults(
        repo,
        applications={
            "applications_bank_of_anthos_enabled": False,
            "applications_microservices_demo_enabled": False,
            "applications_opentelemetry_demo_enabled": True,
            "applications_pod_info_enabled": False,
        },
    )

    with patch(_STDIN) as mock_stdin, patch("questionary.checkbox") as mock_checkbox:
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = []

        variables._applications_from_wizard()

    choices = mock_checkbox.call_args.kwargs["choices"]
    assert [(c.title, c.value, c.checked) for c in choices] == [
        ("Bank of Anthos", "bank_of_anthos", False),
        ("Microservices Demo", "microservices_demo", False),
        ("OpenTelemetry Demo", "opentelemetry_demo", True),
        ("Pod Info", "pod_info", False),
    ]


def test_applications_wizard_checkbox_and_subforms(
    variables: ITBenchEnvironmentVariables, repo: ITBenchRepository
) -> None:
    _write_defaults(
        repo,
        applications={
            "applications_bank_of_anthos_enabled": False,
            "applications_microservices_demo_enabled": False,
            "applications_opentelemetry_demo_enabled": False,
            "applications_pod_info_enabled": False,
            "applications_opentelemetry_demo_load_generator_browser_enabled": False,
            "applications_opentelemetry_demo_load_generator_users": 50,
            "applications_opentelemetry_demo_load_generator_spawn_rate": 5,
        },
    )

    with (
        patch(_STDIN) as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
        patch("questionary.confirm"),
        patch("questionary.text"),
        patch("questionary.form") as mock_form,
    ):
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = ["opentelemetry_demo"]
        mock_form.return_value.ask.return_value = {
            "browser": False,
            "users": "20",
            "spawn_rate": "4",
        }

        result = variables._applications_from_wizard()

    assert result["applications_bank_of_anthos_enabled"] is False
    assert result["applications_microservices_demo_enabled"] is False
    assert result["applications_opentelemetry_demo_enabled"] is True
    assert result["applications_pod_info_enabled"] is False
    assert result["applications_opentelemetry_demo_load_generator_browser_enabled"] is False
    assert result["applications_opentelemetry_demo_load_generator_users"] == 20
    assert result["applications_opentelemetry_demo_load_generator_spawn_rate"] == 4


def test_applications_wizard_bank_of_anthos_selected(
    variables: ITBenchEnvironmentVariables, repo: ITBenchRepository
) -> None:
    _write_defaults(
        repo,
        applications={
            "applications_bank_of_anthos_enabled": False,
            "applications_microservices_demo_enabled": False,
            "applications_opentelemetry_demo_enabled": False,
            "applications_pod_info_enabled": False,
        },
    )

    with (
        patch(_STDIN) as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
        patch("questionary.form") as mock_form,
    ):
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = ["bank_of_anthos"]

        result = variables._applications_from_wizard()

    mock_form.assert_not_called()
    assert result["applications_bank_of_anthos_enabled"] is True
    assert result["applications_microservices_demo_enabled"] is False
    assert result["applications_opentelemetry_demo_enabled"] is False
    assert result["applications_pod_info_enabled"] is False


def test_applications_wizard_non_tty(variables: ITBenchEnvironmentVariables, repo: ITBenchRepository) -> None:
    defaults = {
        "applications_bank_of_anthos_enabled": False,
        "applications_microservices_demo_enabled": False,
        "applications_opentelemetry_demo_enabled": False,
        "applications_pod_info_enabled": False,
    }
    _write_defaults(repo, applications=defaults)

    with patch(_STDIN) as mock_stdin, patch("questionary.checkbox") as mock_checkbox:
        mock_stdin.isatty.return_value = False

        result = variables._applications_from_wizard()

    mock_checkbox.assert_not_called()
    assert result == {**defaults, **_APPLICATION_SETTINGS_OF_THE_LIBRARY}


_APPLICATION_SETTINGS = application_library["opentelemetry-demo"].settings.variables("opentelemetry-demo")

_SCENARIO_VARIABLES = {
    "tools_governance_enabled": True,
    "tools_unlisted_enabled": True,
    "applications_opentelemetry_demo_enabled": True,
    "agents_diagnosis_enabled": True,
    "unrelated": 1,
}


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        (("tools",), {"tools_governance_enabled": True, **_management(True, False, False, False)}),
        (
            ("tools", "applications"),
            {
                "tools_governance_enabled": True,
                **_APPLICATION_SETTINGS,
                "applications_opentelemetry_demo_enabled": True,
                **_management(True, True, False, False),
            },
        ),
        (("tools", "recorders"), {"tools_governance_enabled": True, **_management(True, False, False, True)}),
        (
            ("tools", "applications", "agents"),
            {
                "tools_governance_enabled": True,
                **_APPLICATION_SETTINGS,
                "applications_opentelemetry_demo_enabled": True,
                "agents_diagnosis_enabled": True,
                **_management(True, True, True, False),
            },
        ),
        (
            ("tools", "applications", "agents", "recorders"),
            {
                "tools_governance_enabled": True,
                **_APPLICATION_SETTINGS,
                "applications_opentelemetry_demo_enabled": True,
                "agents_diagnosis_enabled": True,
                **_management(True, True, True, True),
            },
        ),
    ],
)
def test_build_from_scenario_filters_its_variables_by_step(
    variables: ITBenchEnvironmentVariables, tmp_path: Path, steps: tuple[str, ...], expected: dict[str, Any]
) -> None:
    scenario = _scenario(tmp_path, _SCENARIO_VARIABLES)

    assert variables.build(steps, scenario) == expected


def test_build_from_scenario_without_extra_variables(variables: ITBenchEnvironmentVariables, tmp_path: Path) -> None:
    result = variables.build(("tools", "applications"), _scenario(tmp_path, None))

    assert result == {**_APPLICATION_SETTINGS, **_management(True, True, False, False)}


def test_build_from_scenario_lets_its_extra_variables_override_the_application_settings(
    variables: ITBenchEnvironmentVariables, tmp_path: Path
) -> None:
    scenario = _scenario(tmp_path, {"applications_opentelemetry_demo_namespace": "custom"})

    result = variables.build(("tools", "applications"), scenario)

    assert result["applications_opentelemetry_demo_namespace"] == "custom"
    assert result["applications_opentelemetry_demo_service_mesh_enabled"] is False


def test_build_from_scenario_does_not_read_the_role_defaults(
    variables: ITBenchEnvironmentVariables, repo: ITBenchRepository, tmp_path: Path
) -> None:
    _write_defaults(repo, tools={"tools_governance_enabled": True})

    result = variables.build(("tools",), _scenario(tmp_path, {}))

    assert result == _management(True, False, False, False)


def test_build_without_scenario_uses_the_role_defaults_under_the_application_settings(
    variables: ITBenchEnvironmentVariables, repo: ITBenchRepository
) -> None:
    _write_defaults(
        repo,
        tools={"tools_governance_enabled": False},
        applications={
            "applications_opentelemetry_demo_enabled": True,
            "applications_opentelemetry_demo_namespace": "from-the-role",
        },
    )

    with patch(_STDIN) as mock_stdin:
        mock_stdin.isatty.return_value = False

        result = variables.build(("tools", "applications", "agents", "recorders"))

    assert result["tools_governance_enabled"] is False
    assert result["applications_opentelemetry_demo_enabled"] is True
    assert (
        result["applications_opentelemetry_demo_namespace"]
        == _APPLICATION_SETTINGS["applications_opentelemetry_demo_namespace"]
    )
    assert (
        result["applications_bank_of_anthos_namespace"]
        == application_library["bank-of-anthos"].settings.kubernetes.namespace
    )
    assert result["environment_agent_management_enabled"] is True


@pytest.mark.parametrize("steps", [("tools",), ("tools", "recorders")])
def test_build_without_scenario_leaves_the_applications_out_when_they_are_not_deployed(
    variables: ITBenchEnvironmentVariables, repo: ITBenchRepository, steps: tuple[str, ...]
) -> None:
    _write_defaults(
        repo,
        tools={"tools_governance_enabled": False},
        applications={"applications_opentelemetry_demo_enabled": True},
    )

    with patch(_STDIN) as mock_stdin, patch("questionary.checkbox") as mock_checkbox:
        mock_stdin.isatty.return_value = False

        result = variables.build(steps)

    mock_checkbox.assert_not_called()
    assert "applications_opentelemetry_demo_enabled" not in result
    assert result["environment_application_management_enabled"] is False
