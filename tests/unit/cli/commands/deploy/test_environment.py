"""Tests for the deploy environment CLI command."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from click.testing import CliRunner

from itbench.ansible import AnsiblePlaybookError, AnsibleRunnerInvocation
from itbench.cli.commands.deploy.environment import (
    _applications_extra_vars_from_wizard,
    _load_defaults,
    _tools_extra_vars_from_wizard,
    deploy_environment,
)
from itbench.repository import ITBenchRepository
from itbench.run import ITBenchRun
from itbench.workspace import workspace

# ---------------------------------------------------------------------------
# _load_defaults
# ---------------------------------------------------------------------------


def test_load_defaults_merges_all_yaml_files(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text("a: 1\nb: 2\n", encoding="utf-8")
    (tmp_path / "b.yaml").write_text("b: 3\nc: 4\n", encoding="utf-8")

    result = _load_defaults(tmp_path)

    assert result == {"a": 1, "b": 3, "c": 4}


def test_load_defaults_returns_empty_when_no_files(tmp_path: Path) -> None:
    assert _load_defaults(tmp_path) == {}


# ---------------------------------------------------------------------------
# _tools_extra_vars_from_wizard
# ---------------------------------------------------------------------------


def test_tools_extra_vars_from_wizard_checkbox() -> None:
    defaults = {
        "tools_governance_enabled": False,
        "tools_observability_enabled": False,
        "tools_service_mesh_enabled": False,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
    ):
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = ["tools_governance_enabled", "tools_observability_enabled"]

        result = _tools_extra_vars_from_wizard()

    assert result["tools_governance_enabled"] is True
    assert result["tools_observability_enabled"] is True
    assert result["tools_service_mesh_enabled"] is False


def test_tools_wizard_preselects_choices_from_role_defaults() -> None:
    defaults = {
        "tools_governance_enabled": True,
        "tools_observability_enabled": False,
        "tools_service_mesh_enabled": True,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
    ):
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = []

        _tools_extra_vars_from_wizard()

    choices = mock_checkbox.call_args.kwargs["choices"]
    assert [(c.title, c.value, c.checked) for c in choices] == [
        ("Governance", "tools_governance_enabled", True),
        ("Observability", "tools_observability_enabled", False),
        ("Service Mesh", "tools_service_mesh_enabled", True),
    ]


def test_applications_wizard_preselects_choices_from_role_defaults() -> None:
    defaults = {
        "applications_bank_of_anthos_enabled": False,
        "applications_microservices_demo_enabled": False,
        "applications_opentelemetry_demo_enabled": True,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
    ):
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = []

        _applications_extra_vars_from_wizard()

    choices = mock_checkbox.call_args.kwargs["choices"]
    assert [(c.title, c.value, c.checked) for c in choices] == [
        ("Bank of Anthos", "bank_of_anthos", False),
        ("Microservices Demo", "microservices_demo", False),
        ("OpenTelemetry Demo", "opentelemetry_demo", True),
    ]


def test_tools_extra_vars_from_wizard_non_tty() -> None:
    defaults = {
        "tools_governance_enabled": False,
        "tools_observability_enabled": False,
        "tools_service_mesh_enabled": False,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
    ):
        mock_stdin.isatty.return_value = False

        result = _tools_extra_vars_from_wizard()

    mock_checkbox.assert_not_called()
    assert result == defaults


# ---------------------------------------------------------------------------
# _applications_extra_vars_from_wizard
# ---------------------------------------------------------------------------


def test_applications_extra_vars_from_wizard_checkbox_and_subforms() -> None:
    defaults = {
        "applications_bank_of_anthos_enabled": False,
        "applications_microservices_demo_enabled": False,
        "applications_opentelemetry_demo_enabled": False,
        "applications_opentelemetry_demo_kubernetes_autoscaling_enabled": False,
        "applications_opentelemetry_demo_load_generator_browser_enabled": False,
        "applications_opentelemetry_demo_load_generator_users": 50,
        "applications_opentelemetry_demo_load_generator_spawn_rate": 5,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
        patch("questionary.confirm"),
        patch("questionary.text"),
        patch("questionary.form") as mock_form,
    ):
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = ["opentelemetry_demo"]
        mock_form.return_value.ask.return_value = {
            "autoscaling": True,
            "browser": False,
            "users": "20",
            "spawn_rate": "4",
        }

        result = _applications_extra_vars_from_wizard()

    assert result["applications_bank_of_anthos_enabled"] is False
    assert result["applications_microservices_demo_enabled"] is False
    assert result["applications_opentelemetry_demo_enabled"] is True
    assert result["applications_opentelemetry_demo_kubernetes_autoscaling_enabled"] is True
    assert result["applications_opentelemetry_demo_load_generator_browser_enabled"] is False
    assert result["applications_opentelemetry_demo_load_generator_users"] == 20
    assert result["applications_opentelemetry_demo_load_generator_spawn_rate"] == 4


def test_applications_extra_vars_from_wizard_bank_of_anthos_selected() -> None:
    defaults = {
        "applications_bank_of_anthos_enabled": False,
        "applications_microservices_demo_enabled": False,
        "applications_opentelemetry_demo_enabled": False,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
        patch("questionary.form") as mock_form,
    ):
        mock_stdin.isatty.return_value = True
        mock_checkbox.return_value.ask.return_value = ["bank_of_anthos"]

        result = _applications_extra_vars_from_wizard()

    mock_form.assert_not_called()
    assert result["applications_bank_of_anthos_enabled"] is True
    assert result["applications_microservices_demo_enabled"] is False
    assert result["applications_opentelemetry_demo_enabled"] is False


def test_applications_extra_vars_from_wizard_non_tty() -> None:
    defaults = {
        "applications_bank_of_anthos_enabled": False,
        "applications_microservices_demo_enabled": False,
        "applications_opentelemetry_demo_enabled": False,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch("questionary.checkbox") as mock_checkbox,
    ):
        mock_stdin.isatty.return_value = False

        result = _applications_extra_vars_from_wizard()

    mock_checkbox.assert_not_called()
    assert result == defaults


# ---------------------------------------------------------------------------
# deploy_environment command
# ---------------------------------------------------------------------------


def test_deploy_environment_full_success(tmp_path: Path) -> None:
    runner = CliRunner()
    defaults = {
        "tools_governance_enabled": False,
        "tools_observability_enabled": False,
        "applications_bank_of_anthos_enabled": False,
        "applications_microservices_demo_enabled": False,
        "applications_opentelemetry_demo_enabled": False,
    }

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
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
        "environment_tool_management_enabled": True,
        "environment_application_management_enabled": True,
        "environment_agent_management_enabled": True,
        "environment_recorder_management_enabled": True,
    }
    assert invocation.tags == ("install",)
    assert invocation.kubeconfig == "/kube.conf"
    assert invocation.trial == ITBenchRun().trial()
    assert mock_run.call_args.kwargs["verbose"] is False


def test_deploy_environment_writes_the_extra_vars_into_the_trial() -> None:
    runner = CliRunner()
    trial = ITBenchRun().trial(2)

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value={}),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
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


def test_deploy_environment_only_tools(tmp_path: Path) -> None:
    runner = CliRunner()
    tools_defaults = {"tools_governance_enabled": True}

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=tools_defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "tools", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_environment.yaml"
    assert invocation.extra_vars["environment_tool_management_enabled"] is True
    assert invocation.extra_vars["environment_application_management_enabled"] is False
    assert invocation.extra_vars["environment_agent_management_enabled"] is False


def test_deploy_environment_only_applications(tmp_path: Path) -> None:
    runner = CliRunner()
    defaults = {"tools_governance_enabled": False, "applications_opentelemetry_demo_enabled": True}

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "applications", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    invocation = mock_run.call_args.args[0]
    assert invocation.playbook == "manage_environment.yaml"
    assert invocation.extra_vars["environment_tool_management_enabled"] is True
    assert invocation.extra_vars["environment_application_management_enabled"] is True
    assert invocation.extra_vars["environment_agent_management_enabled"] is False


def test_deploy_environment_only_recorders(tmp_path: Path) -> None:
    runner = CliRunner()
    tools_defaults = {"tools_governance_enabled": False}

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=tools_defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "recorders", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    extra_vars = mock_run.call_args.args[0].extra_vars
    assert mock_run.call_args.args[0].playbook == "manage_environment.yaml"
    assert extra_vars["environment_tool_management_enabled"] is True
    assert extra_vars["environment_application_management_enabled"] is False
    assert extra_vars["environment_agent_management_enabled"] is False
    assert extra_vars["environment_recorder_management_enabled"] is True


def test_deploy_environment_only_agents(tmp_path: Path) -> None:
    runner = CliRunner()
    defaults = {"tools_governance_enabled": False, "applications_opentelemetry_demo_enabled": False}

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--only", "agents", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    extra_vars = mock_run.call_args.args[0].extra_vars
    assert extra_vars["environment_tool_management_enabled"] is True
    assert extra_vars["environment_application_management_enabled"] is True
    assert extra_vars["environment_agent_management_enabled"] is True
    assert extra_vars["environment_recorder_management_enabled"] is False


def test_deploy_environment_with_scenario(tmp_path: Path) -> None:
    runner = CliRunner()
    repo = ITBenchRepository(tmp_path / "repo")
    scenario_dir = repo.scenarios / "5"
    scenario_dir.mkdir(parents=True)
    (scenario_dir / "scenario.yaml").write_text("{}", encoding="utf-8")
    extra_vars = {
        "tools_governance_enabled": True,
        "tools_observability_enabled": True,
        "applications_opentelemetry_demo_enabled": True,
    }
    (scenario_dir / "extra_variables.yaml").write_text(yaml.dump(extra_vars), encoding="utf-8")

    with (
        patch("itbench.cli.commands.deploy.environment.repository", repo),
        patch("itbench.cli.options.repository", repo),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = runner.invoke(
            deploy_environment,
            ["--scenario", "5", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    assert mock_run.call_count == 1
    extra_vars = mock_run.call_args.args[0].extra_vars
    assert mock_run.call_args.args[0].playbook == "manage_environment.yaml"
    assert extra_vars["tools_governance_enabled"] is True
    assert extra_vars["tools_observability_enabled"] is True
    assert extra_vars["applications_opentelemetry_demo_enabled"] is True
    assert extra_vars["environment_tool_management_enabled"] is True
    assert extra_vars["environment_application_management_enabled"] is True
    assert extra_vars["environment_recorder_management_enabled"] is True


def test_deploy_environment_with_scenario_forwards_agents_variables(tmp_path: Path) -> None:
    runner = CliRunner()
    repo = ITBenchRepository(tmp_path / "repo")
    scenario_dir = repo.scenarios / "5"
    scenario_dir.mkdir(parents=True)
    (scenario_dir / "scenario.yaml").write_text("{}", encoding="utf-8")
    extra_vars = {
        "tools_governance_enabled": True,
        "agents_diagnosis_enabled": True,
        "agents_remediation_enabled": False,
    }
    (scenario_dir / "extra_variables.yaml").write_text(yaml.dump(extra_vars), encoding="utf-8")

    with (
        patch("itbench.cli.commands.deploy.environment.repository", repo),
        patch("itbench.cli.options.repository", repo),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = runner.invoke(
            deploy_environment,
            ["--scenario", "5", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    extra_vars = mock_run.call_args.args[0].extra_vars
    assert extra_vars["agents_diagnosis_enabled"] is True
    assert extra_vars["agents_remediation_enabled"] is False
    assert extra_vars["environment_agent_management_enabled"] is True


def test_deploy_environment_missing_scenario_suggests_close_matches(tmp_path: Path) -> None:
    runner = CliRunner()
    repo = ITBenchRepository(tmp_path / "repo")
    for scenario_id in ("120", "121"):
        scenario_dir = repo.scenarios / scenario_id
        scenario_dir.mkdir(parents=True)
        (scenario_dir / "scenario.yaml").write_text("{}", encoding="utf-8")

    with (
        patch("itbench.cli.commands.deploy.environment.repository", repo),
        patch("itbench.cli.options.repository", repo),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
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


def test_deploy_environment_verbose_streams_ansible_output() -> None:
    runner = CliRunner()
    tools_defaults = {"tools_governance_enabled": False}

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=tools_defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["-v", "--only", "tools", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.kwargs["verbose"] is True


def test_deploy_environment_playbook_failure_aborts_later_steps(tmp_path: Path) -> None:
    runner = CliRunner()
    tools_defaults = {"tools_governance_enabled": False}
    error = AnsiblePlaybookError("manage_environment.yaml", 2, tmp_path, output="TASK [boom] fatal")

    with (
        patch("itbench.cli.commands.deploy.environment._load_defaults", return_value=tools_defaults),
        patch("itbench.cli.commands.deploy.environment.sys.stdin") as mock_stdin,
        patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=error) as mock_run,
    ):
        mock_stdin.isatty.return_value = False

        result = runner.invoke(deploy_environment, ["--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Environment deploy failed" in result.output
    assert "TASK [boom] fatal" in result.output
    assert mock_run.call_count == 1
