"""Tests for the generate statistics CLI command."""

import json

from pathlib import Path

import yaml

from click.testing import CliRunner

from itbench.cli.commands.generate.statistics import generate_statistics_command
from itbench.library.fault import fault_library

_FAULT = "scaled-to-zero-kubernetes-workload"
_APPLICATION = "opentelemetry-demo"
_TARGET = {"application": _APPLICATION, "kubernetes": {"kind": "Deployment", "name": "email"}}


def _write_scenario(library_root: Path, name: str, content: str) -> None:
    directory = library_root / "library" / "scenarios" / name
    directory.mkdir(parents=True)
    (directory / "scenario.yaml").write_text(content, encoding="utf-8")


def _scenario(**environment: list[str]) -> str:
    return yaml.safe_dump(
        {
            "environment": {"applications": [{"id": _APPLICATION}], **environment},
            "faults": [{"injections": [{"id": _FAULT, "targets": [_TARGET]}]}],
        }
    )


def test_generate_statistics_prints_yaml_to_stdout(library_root: Path) -> None:
    _write_scenario(library_root, "1", _scenario(domains=["sre"]))

    result = CliRunner().invoke(generate_statistics_command, [])

    assert result.exit_code == 0
    report = yaml.safe_load(result.stdout)
    assert report["totals"]["scenarios"] == 1
    assert report["faults"][_FAULT] == {"uses": 1, "scenarios": [1]}
    assert report["domains"]["sre"] == {"uses": 1, "scenarios": [1]}
    assert _FAULT not in report["unused"]["faults"]


def test_generate_statistics_json_format(library_root: Path) -> None:
    _write_scenario(library_root, "1", _scenario(domains=["sre"]))

    result = CliRunner().invoke(generate_statistics_command, ["--format", "json"])

    assert result.exit_code == 0
    report = json.loads(result.stdout)
    assert report["totals"]["scenarios"] == 1
    assert report["faults"][_FAULT] == {"uses": 1, "scenarios": [1]}
    assert "unknown" not in report


def test_generate_statistics_skips_scenarios_with_unknown_faults(library_root: Path) -> None:
    _write_scenario(
        library_root, "1", yaml.safe_dump({"environment": {}, "faults": [{"injections": [{"id": "not-in-library"}]}]})
    )

    result = CliRunner().invoke(generate_statistics_command, [], env={"COLUMNS": "300"})

    assert result.exit_code == 0
    assert "Skipped scenario 1" in result.stderr
    assert yaml.safe_load(result.stdout)["totals"]["scenarios"] == 0


def test_generate_statistics_output_writes_file(library_root: Path) -> None:
    _write_scenario(library_root, "1", _scenario(domains=["sre"]))
    target = library_root / "nested" / "report.json"

    result = CliRunner().invoke(
        generate_statistics_command, ["--format", "json", "--output", str(target)], env={"COLUMNS": "300"}
    )

    assert result.exit_code == 0
    assert "Generated statistics" in result.stdout
    report = json.loads(target.read_text(encoding="utf-8"))
    assert report["totals"]["scenarios"] == 1
    assert report["domains"]["sre"] == {"uses": 1, "scenarios": [1]}


def test_generate_statistics_lists_retired_and_converted_faults_as_inactive(library_root: Path) -> None:
    expected = sorted(slug for slug, fault in fault_library.items() if fault.is_inactive)

    result = CliRunner().invoke(generate_statistics_command, [])

    report = yaml.safe_load(result.stdout)
    assert expected
    assert report["inactive"]["faults"] == expected
    assert not set(expected) & set(report["unused"]["faults"])


def test_generate_statistics_reports_skipped_scenarios_on_stderr(library_root: Path) -> None:
    _write_scenario(library_root, "1", ": invalid: yaml: [")

    result = CliRunner().invoke(generate_statistics_command, [], env={"COLUMNS": "300"})

    assert result.exit_code == 0
    assert "Skipped scenario 1" in result.stderr
    assert "Skipped scenario" not in result.stdout
    assert yaml.safe_load(result.stdout)["totals"]["scenarios"] == 0
