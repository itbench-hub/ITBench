"""Tests for the explain scenario CLI command."""

import json

from pathlib import Path
from typing import Any

import yaml

from click.testing import CliRunner

from itbench.cli.commands.explain.scenario import explain_scenario

_FAULT = "crashing-kubernetes-workload-init-container"
_TARGET = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "recommendation"}}

_SCENARIO: dict[str, Any] = {
    "environment": {"applications": [{"id": "opentelemetry-demo"}], "domains": ["sre"]},
    "faults": [
        {
            "injections": [
                {
                    "id": _FAULT,
                    "targets": [
                        {
                            "application": "opentelemetry-demo",
                            "kubernetes": {"kind": "Deployment", "name": "recommendation"},
                        }
                    ],
                }
            ],
            "waitFor": {
                "preInjection": [{"id": "pause-execution"}],
                "postInjection": [
                    {
                        "id": "delete-workload-pods",
                        "workload": {
                            "apiVersion": "apps/v1",
                            "kind": "Deployment",
                            "name": "email",
                            "namespace": "otel-demo",
                        },
                    }
                ],
            },
        }
    ],
}


def _write_scenario(library_root: Path, scenario_id: str, scenario: dict[str, Any] | None = None) -> None:
    directory = library_root / "library" / "scenarios" / scenario_id
    directory.mkdir(parents=True)
    (directory / "scenario.yaml").write_text(yaml.safe_dump(scenario or _SCENARIO), encoding="utf-8")


def _invoke(args: list[str]) -> Any:
    return CliRunner().invoke(explain_scenario, args, env={"COLUMNS": "200"})


def test_explain_scenario_renders_header_and_faults(library_root: Path) -> None:
    _write_scenario(library_root, "16")

    result = _invoke(["16"])

    assert result.exit_code == 0
    assert "SCENARIO" in result.output
    assert "Scenario 16" in result.output
    assert "sre" in result.output
    assert "opentelemetry-demo" in result.output
    assert _FAULT in result.output
    assert "Deployment recommendation (opentelemetry-demo)" in result.output


def test_explain_scenario_renders_waiters(library_root: Path) -> None:
    _write_scenario(library_root, "16")

    result = _invoke(["16"])

    assert "pause-execution" in result.output
    assert "delete-workload-pods" in result.output


def test_explain_scenario_hides_unused_waiter_columns(library_root: Path) -> None:
    scenario = {
        "environment": {"applications": [{"id": "opentelemetry-demo"}], "domains": ["sre"]},
        "faults": [{"injections": [{"id": _FAULT, "targets": [_TARGET]}]}],
    }
    _write_scenario(library_root, "16", scenario=scenario)

    result = _invoke(["16"])

    assert result.exit_code == 0
    assert "Injection / targets" in result.output
    assert "Wait before" not in result.output
    assert "Wait after" not in result.output


def test_explain_scenario_shows_only_used_waiter_column(library_root: Path) -> None:
    scenario = {
        "environment": {"applications": [{"id": "opentelemetry-demo"}], "domains": []},
        "faults": [
            {
                "injections": [{"id": _FAULT, "targets": [_TARGET]}],
                "waitFor": {"postInjection": [{"id": "pause-execution"}]},
            }
        ],
    }
    _write_scenario(library_root, "16", scenario=scenario)

    result = _invoke(["16"])

    assert "Wait after" in result.output
    assert "Wait before" not in result.output


def test_explain_scenario_escapes_markup(library_root: Path) -> None:
    target = {
        "application": "opentelemetry-demo",
        "kubernetes": {"kind": "Deployment", "name": "[bold]recommendation[/bold]"},
    }
    scenario = {
        "environment": {"applications": [], "domains": []},
        "faults": [{"injections": [{"id": _FAULT, "targets": [target]}]}],
    }
    _write_scenario(library_root, "16", scenario=scenario)

    result = _invoke(["16"])

    assert "[bold]recommendation[/bold]" in result.output


def test_explain_scenario_json_output(library_root: Path) -> None:
    _write_scenario(library_root, "16")

    result = _invoke(["16", "--format", "json"])

    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["id"] == "16"
    assert data["environment"]["domains"] == ["sre"]
    assert "ground_truth" not in data


def test_explain_scenario_yaml_output(library_root: Path) -> None:
    _write_scenario(library_root, "16")

    result = _invoke(["16", "--format", "yaml"])

    assert result.exit_code == 0
    data = yaml.safe_load(result.output)
    assert data["id"] == "16"
    assert "ground_truth" not in data


def test_explain_scenario_unknown_id(library_root: Path) -> None:
    _write_scenario(library_root, "16")

    result = _invoke(["999"])

    assert result.exit_code == 1
    assert "not found" in result.output
    assert "itbench list scenarios" in result.output


def test_explain_scenario_unknown_id_suggests_close_match(library_root: Path) -> None:
    _write_scenario(library_root, "16")

    result = _invoke(["160"])

    assert result.exit_code == 1
    assert "Did you mean" in result.output
    assert "16" in result.output


def test_explain_scenario_rejects_path_traversal(library_root: Path) -> None:
    _write_scenario(library_root, "16")

    result = _invoke(["../.."])

    assert result.exit_code == 2


def test_explain_scenario_invalid_yaml(library_root: Path) -> None:
    _write_scenario(library_root, "16")
    (library_root / "library" / "scenarios" / "16" / "scenario.yaml").write_text("a: [unclosed", encoding="utf-8")

    result = _invoke(["16"])

    assert result.exit_code == 1
    assert "Failed to parse scenario.yaml" in result.output


def test_explain_scenario_non_mapping_yaml(library_root: Path) -> None:
    _write_scenario(library_root, "16")
    (library_root / "library" / "scenarios" / "16" / "scenario.yaml").write_text("- a\n- b\n", encoding="utf-8")

    result = _invoke(["16"])

    assert result.exit_code == 1
    assert "must contain a YAML mapping" in result.output


def test_explain_scenario_unknown_fault(library_root: Path) -> None:
    scenario = {"environment": {}, "faults": [{"injections": [{"id": "not-in-library"}]}]}
    _write_scenario(library_root, "16", scenario=scenario)

    result = _invoke(["16"])

    assert result.exit_code == 1
    assert "Unknown fault 'not-in-library'" in result.output
