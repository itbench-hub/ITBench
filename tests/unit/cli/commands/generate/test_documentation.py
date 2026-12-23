"""Tests for the generate documentation CLI command."""

from pathlib import Path

import pytest
import yaml

from click.testing import CliRunner

from itbench.cli.commands.generate.documentation import generate_documentation_command
from itbench.documentation import ITBenchDocumentation
from itbench.library.application import application_library
from itbench.library.fault import fault_library
from itbench.library.waiter import waiter_collection

_table = ITBenchDocumentation._table


@pytest.fixture
def docs_dir(library_root: Path) -> Path:
    """Point the repository root at a temporary directory and return where documentation is written."""
    return library_root / "documentation" / "library"


def test_table_renders_header_separator_and_rows() -> None:
    assert _table(["Slug", "ID"], [["`a`", "1"], ["`b`", "2"]]) == [
        "| Slug | ID |",
        "| ---- | -- |",
        "| `a` | 1 |",
        "| `b` | 2 |",
    ]


def test_table_without_rows_is_header_and_separator_only() -> None:
    assert _table(["A"], []) == ["| A |", "| - |"]


def test_generate_documentation_accepts_no_output_location() -> None:
    result = CliRunner().invoke(generate_documentation_command, ["--output-dir", "/elsewhere"])

    assert result.exit_code == 2
    assert "No such option" in result.output


def test_generate_documentation_creates_all_files(docs_dir: Path) -> None:
    result = CliRunner().invoke(generate_documentation_command, [])

    assert result.exit_code == 0
    assert (docs_dir / "applications.md").exists()
    assert (docs_dir / "faults.md").exists()
    assert (docs_dir / "waiters.md").exists()
    assert (docs_dir / "scenarios.md").exists()


def test_generate_applications_documentation_content(docs_dir: Path) -> None:
    CliRunner().invoke(generate_documentation_command, [])

    content = (docs_dir / "applications.md").read_text(encoding="utf-8")
    slug = next(iter(application_library))
    assert slug in content
    assert application_library[slug].name in content


def test_generate_faults_documentation_content(docs_dir: Path) -> None:
    CliRunner().invoke(generate_documentation_command, [])

    content = (docs_dir / "faults.md").read_text(encoding="utf-8")
    slug = next(iter(sorted(fault_library)))
    assert slug in content


def test_generate_waiters_documentation_content(docs_dir: Path) -> None:
    CliRunner().invoke(generate_documentation_command, [])

    content = (docs_dir / "waiters.md").read_text(encoding="utf-8")
    waiter_id = next(iter(waiter_collection))
    assert waiter_id in content
    assert waiter_collection[waiter_id].name in content


def test_generate_scenarios_documentation_with_scenarios(library_root: Path, docs_dir: Path) -> None:
    scenario_dir = library_root / "library" / "scenarios" / "1"
    scenario_dir.mkdir(parents=True)
    target = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}}
    scenario = {
        "environment": {"applications": [{"id": "opentelemetry-demo"}]},
        "faults": [{"injections": [{"id": "scaled-to-zero-kubernetes-workload", "targets": [target]}]}],
    }
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")

    result = CliRunner().invoke(generate_documentation_command, [])

    assert result.exit_code == 0
    content = (docs_dir / "scenarios.md").read_text(encoding="utf-8")
    assert "opentelemetry-demo" in content
    assert "scaled-to-zero-kubernetes-workload" in content
