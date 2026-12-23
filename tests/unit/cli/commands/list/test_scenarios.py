"""Tests for the list scenarios CLI command."""

import json

from pathlib import Path

import yaml

from click.testing import CliRunner

from itbench.cli.commands.list.scenarios import list_scenarios

_FAULT = "scaled-to-zero-kubernetes-workload"
_TARGET = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}}


def _write_scenario(library_root: Path, name: str, data: dict | None, raw: str | None = None) -> None:
    scenario_dir = library_root / "library" / "scenarios" / name
    scenario_dir.mkdir(parents=True)
    content = raw if raw is not None else yaml.dump(data)
    (scenario_dir / "scenario.yaml").write_text(content, encoding="utf-8")


def test_list_scenarios_empty_directory(library_root: Path) -> None:
    (library_root / "library" / "scenarios").mkdir()

    result = CliRunner().invoke(list_scenarios, [])

    assert result.exit_code == 0
    assert "No scenarios found" in result.output


def test_list_scenarios_shows_entries(library_root: Path) -> None:
    _write_scenario(
        library_root,
        "1",
        {
            "environment": {"applications": [{"id": "opentelemetry-demo"}], "domains": ["sre"]},
            "faults": [{"injections": [{"id": _FAULT, "targets": [_TARGET]}]}],
        },
    )

    result = CliRunner().invoke(list_scenarios, [], env={"COLUMNS": "300"})

    assert result.exit_code == 0
    assert "opentelemetry-demo" in result.output
    assert _FAULT in result.output
    assert "1 scenario(s) found" in result.output


def test_list_scenarios_sorted_numerically(library_root: Path) -> None:
    for name in ("10", "2", "1"):
        _write_scenario(library_root, name, {"environment": {}, "faults": []})

    result = CliRunner().invoke(list_scenarios, ["--format", "json"])

    assert [row["id"] for row in json.loads(result.output)] == ["1", "2", "10"]


def test_list_scenarios_reports_malformed_yaml(library_root: Path) -> None:
    _write_scenario(library_root, "1", None, raw=": invalid: yaml: [")

    result = CliRunner().invoke(list_scenarios, [])

    assert result.exit_code == 0
    assert "Skipped scenario 1" in result.output
    assert "No scenarios found" in result.output


def test_list_scenarios_reports_empty_file(library_root: Path) -> None:
    _write_scenario(library_root, "1", None, raw="")

    result = CliRunner().invoke(list_scenarios, [])

    assert result.exit_code == 0
    assert "Skipped scenario 1" in result.output


def test_list_scenarios_reports_unknown_fault(library_root: Path) -> None:
    _write_scenario(library_root, "1", {"environment": {}, "faults": [{"injections": [{"id": "not-in-library"}]}]})

    result = CliRunner().invoke(list_scenarios, [], env={"COLUMNS": "300"})

    assert result.exit_code == 0
    assert "Skipped scenario 1" in result.output
    assert "No scenarios found" in result.output


def test_list_scenarios_json_output(library_root: Path) -> None:
    _write_scenario(
        library_root,
        "7",
        {
            "environment": {"applications": [{"id": "opentelemetry-demo"}], "domains": ["sre"]},
            "faults": [{"injections": [{"id": _FAULT, "targets": [_TARGET]}]}],
        },
    )

    result = CliRunner().invoke(list_scenarios, ["--format", "json"])

    assert result.exit_code == 0
    assert json.loads(result.output) == [
        {"id": "7", "domains": ["sre"], "applications": ["opentelemetry-demo"], "faults": [_FAULT]},
    ]


def test_list_scenarios_yaml_output(library_root: Path) -> None:
    _write_scenario(library_root, "7", {"environment": {"domains": ["sre"]}, "faults": []})

    result = CliRunner().invoke(list_scenarios, ["--format", "yaml"])

    assert result.exit_code == 0
    assert yaml.safe_load(result.output)[0]["id"] == "7"
