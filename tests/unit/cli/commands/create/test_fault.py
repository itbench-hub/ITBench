"""Tests for the interactive create fault CLI command."""

import io

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from click.testing import CliRunner

from itbench.cli.commands.create.fault import create_fault_command


def test_create_fault_command_abort_on_empty_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminal_input: io.BytesIO
) -> None:
    runner = CliRunner()
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path))

    with patch("questionary.text") as mock_text:
        mock_text.return_value.ask.return_value = ""

        result = runner.invoke(create_fault_command, [], input=terminal_input)

        assert result.exit_code == 2
        assert "Fault name is required" in result.output


@pytest.mark.parametrize(
    ("kinds", "expected"),
    [
        (["Deployment"], [{"kubernetes": "KubernetesWorkload"}]),
        (
            ["Deployment", "Deployment"],
            [{"kubernetes": "KubernetesWorkload"}, {"kubernetes": "KubernetesWorkload"}],
        ),
        (
            ["Service", "StatefulSet"],
            [{"kubernetes": "KubernetesService"}, {"kubernetes": "KubernetesWorkload"}],
        ),
    ],
)
def test_create_fault_command_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    terminal_input: io.BytesIO,
    kinds: list[str],
    expected: list[dict[str, str]],
) -> None:
    runner = CliRunner()
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path))

    library_dir = tmp_path / "library" / "faults"

    with (
        patch("questionary.text") as mock_text,
        patch("questionary.select") as mock_select,
        patch("questionary.checkbox") as mock_checkbox,
        patch("questionary.confirm") as mock_confirm,
    ):
        mock_text.side_effect = [
            MagicMock(ask=MagicMock(return_value="Crash Pods")),  # name
            MagicMock(ask=MagicMock(return_value="Crashes all pods")),  # description
            MagicMock(ask=MagicMock(return_value="Pods in CrashLoop")),  # expectation
            MagicMock(ask=MagicMock(return_value="https://example.com/docs")),  # resources link 1
            MagicMock(ask=MagicMock(return_value="")),  # empty to finish resources
        ]
        mock_select.side_effect = [
            MagicMock(ask=MagicMock(return_value="Kubernetes")),  # platform
            *[MagicMock(ask=MagicMock(return_value=kind)) for kind in kinds],  # target kind of each position
        ]
        mock_checkbox.side_effect = [
            MagicMock(ask=MagicMock(return_value=["Deployment"])),  # tags
            MagicMock(ask=MagicMock(return_value=["KubePodCrashLooping"])),  # alerts
        ]
        mock_confirm.side_effect = [
            MagicMock(ask=MagicMock(return_value=position < len(kinds))) for position in range(1, len(kinds) + 1)
        ]  # add another target

        result = runner.invoke(create_fault_command, [], input=terminal_input)

        assert result.exit_code == 0
        assert "Created fault at" in result.output

        created_yaml = library_dir / "crash-pods.yaml"
        assert created_yaml.exists()
        data = yaml.safe_load(created_yaml.read_text(encoding="utf-8"))
        assert list(data) == [
            "description",
            "expectation",
            "name",
            "platform",
            "resources",
            "signals",
            "tags",
            "targets",
        ]
        assert data["name"] == "Crash Pods"
        assert data["platform"] == "Kubernetes"
        assert data["tags"] == ["Deployment"]
        assert data["signals"]["prometheus"]["alerts"] == [{"name": "KubePodCrashLooping", "state": "firing"}]
        assert data["targets"] == expected

        task = tmp_path / "project" / "roles" / "faults" / "tasks" / "inject_crash_pods.yaml"
        assert task.exists()
        assert "crash-pods" in task.read_text(encoding="utf-8")


def test_create_fault_command_non_tty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path))

    with patch("itbench.cli.prompt.sys.stdin") as mock_stdin:
        mock_stdin.isatty.return_value = False
        result = runner.invoke(create_fault_command, [])
        assert result.exit_code == 1
        assert "Input is not interactive" in result.output
