"""Tests for the interactive create scenario CLI command."""

import io

from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from click.testing import CliRunner

from itbench.cli.commands.create.scenario import (
    _ask_target,
    create_scenario_command,
)
from itbench.library.application import application_library
from itbench.library.fault import fault_library
from itbench.models.entries.fault import ITBenchLibraryFaultEntry, Tags, TargetReference
from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.kubernetes import KubernetesObjectKind, kind_matches_constraint


def test_ask_target_returns_fault_target() -> None:
    fault_id = next(fid for fid, f in fault_library.items() if f.targets)

    with (
        patch("questionary.select") as mock_select,
        patch("questionary.text") as mock_text,
    ):
        mock_select.return_value.ask.return_value = "Deployment"
        mock_text.side_effect = [MagicMock(ask=MagicMock(return_value="target-service"))]
        target = _ask_target(fault_id, ["opentelemetry-demo"], 1)

    assert target.application == "opentelemetry-demo"
    assert target.kubernetes.kind == "Deployment"
    assert target.kubernetes.name == "target-service"


def test_ask_target_asks_for_the_application_when_there_are_several() -> None:
    fault_id = next(fid for fid, f in fault_library.items() if f.targets)

    with patch("questionary.select") as mock_select, patch("questionary.text") as mock_text:
        mock_select.side_effect = [
            MagicMock(ask=MagicMock(return_value="bank-of-anthos")),  # target application
            MagicMock(ask=MagicMock(return_value="Deployment")),  # target kind
        ]
        mock_text.side_effect = [MagicMock(ask=MagicMock(return_value="frontend"))]

        target = _ask_target(fault_id, ["opentelemetry-demo", "bank-of-anthos"], 1)

    assert target.application == "bank-of-anthos"


def test_ask_target_suggests_the_kind_that_the_fault_declares_at_the_position() -> None:
    fault = ITBenchLibraryFaultEntry(
        name="Two Target Fault",
        description="d",
        expectation="e",
        platform=ITBenchPlatform.Kubernetes,
        tags=[Tags.Deployment],
        targets=[
            TargetReference(kubernetes=KubernetesObjectKind.KubernetesWorkload),
            TargetReference(kubernetes=KubernetesObjectKind.KubernetesService),
        ],
    )

    with (
        patch("itbench.cli.commands.create.scenario.fault_library", {fault.id: fault}),
        patch("questionary.select") as mock_select,
        patch("questionary.text") as mock_text,
    ):
        mock_select.return_value.ask.return_value = "Service"
        mock_text.return_value.ask.return_value = "email"
        _ask_target(fault.id, ["opentelemetry-demo"], 1)
        first_prompt = mock_select.call_args
        _ask_target(fault.id, ["opentelemetry-demo"], 2)
        second_prompt = mock_select.call_args

    assert first_prompt.args[0] == "    Target 1 kind:"
    assert kind_matches_constraint(first_prompt.kwargs["default"], KubernetesObjectKind.KubernetesWorkload)
    assert second_prompt.args[0] == "    Target 2 kind:"
    assert second_prompt.kwargs["default"] == "Service"


def test_create_scenario_command_abort_no_apps(terminal_input: io.BytesIO) -> None:
    runner = CliRunner()
    with patch("questionary.checkbox") as mock_checkbox:
        mock_checkbox.return_value.ask.return_value = []

        result = runner.invoke(create_scenario_command, [], input=terminal_input)

        assert result.exit_code == 2
        assert "At least one application is required" in result.output


def test_create_scenario_command_success(library_root: Path, terminal_input: io.BytesIO) -> None:
    runner = CliRunner()
    scenarios_dir = library_root / "library" / "scenarios"
    first_app_id = next(iter(application_library))
    # TODO: Pick a fault that is guaranteed to have targets so the confirm sequence is deterministic.
    fault_id_with_targets = next(fid for fid, f in fault_library.items() if f.targets)

    with (
        patch("questionary.checkbox") as mock_checkbox,
        patch("questionary.select") as mock_select,
        patch("questionary.autocomplete") as mock_autocomplete,
        patch("questionary.confirm") as mock_confirm,
        patch("questionary.text") as mock_text,
    ):
        mock_checkbox.return_value.ask.return_value = [first_app_id]
        mock_select.side_effect = [
            MagicMock(ask=MagicMock(return_value="sre")),  # domain
            MagicMock(ask=MagicMock(return_value="Deployment")),  # target kind
        ]
        mock_autocomplete.side_effect = [
            MagicMock(ask=MagicMock(return_value=fault_id_with_targets)),
        ]
        mock_text.side_effect = [
            MagicMock(ask=MagicMock(return_value="app-deployment")),  # target name
            MagicMock(ask=MagicMock(return_value="replicas")),  # extra var key
            MagicMock(ask=MagicMock(return_value="3")),  # extra var value
        ]
        mock_confirm.side_effect = [
            MagicMock(ask=MagicMock(return_value=False)),  # no extra injection in block
            MagicMock(ask=MagicMock(return_value=False)),  # no extra fault blocks
            MagicMock(ask=MagicMock(return_value=True)),  # yes, add extra_variables
            MagicMock(ask=MagicMock(return_value=False)),  # no extra variable
        ]

        result = runner.invoke(create_scenario_command, [], input=terminal_input)

        assert result.exit_code == 0
        assert "Created scenario →" in result.output

        created_scenario = scenarios_dir / "1" / "scenario.yaml"
        assert created_scenario.exists()
        data = yaml.safe_load(created_scenario.read_text(encoding="utf-8"))
        assert len(data["environment"]["applications"]) == 1
        assert data["environment"]["applications"][0]["id"] == first_app_id
        assert "sre" in data["environment"]["domains"]
        assert len(data["faults"]) == 1
        assert data["faults"][0]["injections"][0]["targets"] == [
            {"application": first_app_id, "kubernetes": {"kind": "Deployment", "name": "app-deployment"}}
        ]

        extra_vars_file = scenarios_dir / "1" / "extra_variables.yaml"
        assert extra_vars_file.exists()
        ev_data = yaml.safe_load(extra_vars_file.read_text(encoding="utf-8"))
        assert ev_data["replicas"] == 3


def test_create_scenario_command_non_tty() -> None:
    runner = CliRunner()
    with patch("itbench.cli.prompt.sys.stdin") as mock_stdin:
        mock_stdin.isatty.return_value = False
        result = runner.invoke(create_scenario_command, [])
        assert result.exit_code == 1
        assert "Input is not interactive" in result.output
