"""Tests for the deploy environment CLI command."""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import yaml

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.commands.deploy.environment import deploy_environment
from itbench.library.application import application_library
from itbench.repository import ITBenchRepository
from itbench.run import ITBenchRun
from itbench.workspace import workspace

_STDIN = "itbench.cli.environment_variables.sys.stdin"

# The settings of every application of the library, named as the variables of the ``applications`` role.
_APPLICATION_SETTINGS = {
    key: value for app_id, app in application_library.items() for key, value in app.settings.variables(app_id).items()
}
_OTEL_SETTINGS = application_library["opentelemetry-demo"].settings.variables("opentelemetry-demo")


@pytest.fixture
def repo(library_root: Path) -> ITBenchRepository:
    """A repository that ``ITBENCH_REPOSITORY_PATH`` points at: the role defaults are empty, the library is real."""
    return ITBenchRepository(library_root)


def _write_defaults(
    repo: ITBenchRepository, tools: dict[str, Any] | None = None, applications: dict[str, Any] | None = None
) -> None:
    """Write the role defaults that the wizards read."""
    for directory, defaults in ((repo.tools_defaults, tools), (repo.applications_defaults, applications)):
        if defaults is not None:
            directory.mkdir(parents=True)
            (directory / "main.yaml").write_text(yaml.safe_dump(defaults), encoding="utf-8")


def test_deploy_environment_full_success(repo: ITBenchRepository) -> None:
    runner = CliRunner()
    _write_defaults(
        repo,
        tools={"tools_governance_enabled": False, "tools_observability_enabled": False},
        applications={
            "applications_bank_of_anthos_enabled": False,
            "applications_microservices_demo_enabled": False,
            "applications_opentelemetry_demo_enabled": False,
            "applications_pod_info_enabled": False,
        },
    )

    with (
        patch(_STDIN) as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Environment deployed successfully" in result.output
    mock_run.assert_called_once()
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_environment.yaml"
    assert invocation.extra_vars == {
        "tools_governance_enabled": False,
        "tools_observability_enabled": False,
        "applications_bank_of_anthos_enabled": False,
        "applications_microservices_demo_enabled": False,
        "applications_opentelemetry_demo_enabled": False,
        "applications_pod_info_enabled": False,
        **_APPLICATION_SETTINGS,
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": True,
        "environment_agent_management_enabled": True,
        "environment_recorder_management_enabled": True,
    }
    assert invocation.tags == ("install",)
    assert invocation.kubeconfig == "/kube.conf"
    assert invocation.trial == ITBenchRun().trial()
    assert mock_run.call_args.kwargs["verbose"] is False


def test_deploy_environment_writes_the_extra_vars_into_the_trial(repo: ITBenchRepository) -> None:
    runner = CliRunner()
    trial = ITBenchRun().trial(2)

    with (
        patch(_STDIN) as mock_stdin,
        patch("ansible_runner.run", return_value=MagicMock(rc=0)) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--trial", "2", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    kwargs = mock_run.call_args.kwargs
    artifact_dir = Path(kwargs["artifact_dir"])
    assert kwargs["extravars"]["itbench_trial_workspace_directory"]["records"] == str(
        workspace.runs.trial(trial).directory
    )
    assert artifact_dir.parent == workspace.runs.trial(trial).invocations_directory
    assert (artifact_dir / "extra_vars.json").is_file()


def test_deploy_environment_only_tools(repo: ITBenchRepository) -> None:
    runner = CliRunner()
    _write_defaults(repo, tools={"tools_governance_enabled": True})

    with (
        patch(_STDIN) as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "tools", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_environment.yaml"
    assert invocation.extra_vars == {
        "tools_governance_enabled": True,
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": False,
        "environment_agent_management_enabled": False,
        "environment_recorder_management_enabled": False,
    }


def test_deploy_environment_only_applications(repo: ITBenchRepository) -> None:
    runner = CliRunner()
    _write_defaults(
        repo,
        tools={"tools_governance_enabled": False},
        applications={"applications_opentelemetry_demo_enabled": True},
    )

    with (
        patch(_STDIN) as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "applications", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_environment.yaml"
    assert invocation.extra_vars == {
        "tools_governance_enabled": False,
        "applications_opentelemetry_demo_enabled": True,
        **_APPLICATION_SETTINGS,
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": True,
        "environment_agent_management_enabled": False,
        "environment_recorder_management_enabled": False,
    }


def test_deploy_environment_only_recorders(repo: ITBenchRepository) -> None:
    runner = CliRunner()
    _write_defaults(
        repo,
        tools={"tools_governance_enabled": False},
        applications={"applications_opentelemetry_demo_enabled": True},
    )

    with (
        patch(_STDIN) as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "recorders", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    assert mock_run.call_args.args[0].playbook == "manage_environment.yaml"
    assert mock_run.call_args.args[0].extra_vars == {
        "tools_governance_enabled": False,
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": False,
        "environment_agent_management_enabled": False,
        "environment_recorder_management_enabled": True,
    }


def test_deploy_environment_only_agents(repo: ITBenchRepository) -> None:
    runner = CliRunner()
    _write_defaults(
        repo,
        tools={"tools_governance_enabled": False},
        applications={"applications_opentelemetry_demo_enabled": False},
    )

    with (
        patch(_STDIN) as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "agents", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    assert mock_run.call_args.args[0].extra_vars == {
        "tools_governance_enabled": False,
        "applications_opentelemetry_demo_enabled": False,
        **_APPLICATION_SETTINGS,
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": True,
        "environment_agent_management_enabled": True,
        "environment_recorder_management_enabled": False,
    }


def _write_scenario(library_root: Path, scenario_id: str) -> Path:
    scenario_dir = library_root / "library" / "scenarios" / scenario_id
    scenario_dir.mkdir(parents=True)
    target = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}}
    scenario = {
        "environment": {"applications": [{"id": "opentelemetry-demo"}], "domains": ["sre"]},
        "faults": [{"injections": [{"id": "scaled-to-zero-kubernetes-workload", "targets": [target]}]}],
    }
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")
    return scenario_dir


def test_deploy_environment_with_scenario(library_root: Path) -> None:
    runner = CliRunner()
    scenario_dir = _write_scenario(library_root, "5")
    extra_vars = {
        "tools_governance_enabled": True,
        "tools_observability_enabled": True,
        "applications_opentelemetry_demo_enabled": True,
    }
    (scenario_dir / "extra_variables.yaml").write_text(yaml.dump(extra_vars), encoding="utf-8")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(
            deploy_environment,
            ["--scenario", "5", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    assert "Loaded configuration from scenario 5" in result.output
    assert mock_run.call_count == 1
    assert mock_run.call_args.args[0].playbook == "manage_environment.yaml"
    assert mock_run.call_args.args[0].extra_vars == {
        "tools_governance_enabled": True,
        "tools_observability_enabled": True,
        "applications_opentelemetry_demo_enabled": True,
        **_OTEL_SETTINGS,
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": True,
        "environment_agent_management_enabled": True,
        "environment_recorder_management_enabled": True,
    }


def test_deploy_environment_with_scenario_forwards_agents_variables(library_root: Path) -> None:
    runner = CliRunner()
    scenario_dir = _write_scenario(library_root, "5")
    extra_vars = {
        "tools_governance_enabled": True,
        "agents_diagnosis_enabled": True,
        "agents_remediation_enabled": False,
    }
    (scenario_dir / "extra_variables.yaml").write_text(yaml.dump(extra_vars), encoding="utf-8")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(
            deploy_environment,
            ["--scenario", "5", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    extra_vars = mock_run.call_args.args[0].extra_vars
    assert extra_vars["agents_diagnosis_enabled"] is True
    assert extra_vars["agents_remediation_enabled"] is False
    assert extra_vars["environment_agent_management_enabled"] is True


def test_deploy_environment_with_scenario_and_only_tools_drops_the_other_variables(library_root: Path) -> None:
    runner = CliRunner()
    scenario_dir = _write_scenario(library_root, "5")
    extra_vars = {
        "tools_governance_enabled": True,
        "applications_opentelemetry_demo_enabled": True,
        "agents_diagnosis_enabled": True,
    }
    (scenario_dir / "extra_variables.yaml").write_text(yaml.dump(extra_vars), encoding="utf-8")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(deploy_environment, ["--scenario", "5", "--only", "tools", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].extra_vars == {
        "tools_governance_enabled": True,
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": False,
        "environment_agent_management_enabled": False,
        "environment_recorder_management_enabled": False,
    }


def test_deploy_environment_missing_scenario_suggests_close_matches(library_root: Path) -> None:
    runner = CliRunner()
    for scenario_id in ("120", "121"):
        _write_scenario(library_root, scenario_id)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(
            deploy_environment,
            ["--scenario", "12", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 1
    assert "not found" in result.output
    assert "Did you mean" in result.output
    mock_run.assert_not_called()


def test_deploy_environment_scenario_must_be_an_integer() -> None:
    runner = CliRunner()

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = runner.invoke(deploy_environment, ["--scenario", "../x", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 2
    mock_run.assert_not_called()


def test_deploy_environment_verbose_streams_ansible_output(repo: ITBenchRepository) -> None:
    runner = CliRunner()
    _write_defaults(repo, tools={"tools_governance_enabled": False})

    with (
        patch(_STDIN) as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["-v", "--only", "tools", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.kwargs["verbose"] is True


def test_deploy_environment_playbook_failure_aborts_later_steps(repo: ITBenchRepository, tmp_path: Path) -> None:
    runner = CliRunner()
    _write_defaults(repo, tools={"tools_governance_enabled": False})
    error = AnsibleRunnerInvocationError("manage_environment.yaml", 2, tmp_path, output="TASK [boom] fatal")

    with (
        patch(_STDIN) as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Environment deploy failed" in result.output
    assert "TASK [boom] fatal" in result.output
    assert mock_run.call_count == 1
