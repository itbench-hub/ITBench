"""Tests for the ITBench repository path resolver."""

from pathlib import Path

import pytest

from itbench.repository import ITBenchRepository


def test_explicit_root_wins_over_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path / "env"))

    repo = ITBenchRepository(tmp_path / "explicit")

    assert repo.root == tmp_path / "explicit"
    assert repo.library == tmp_path / "explicit" / "library"
    assert repo.faults == tmp_path / "explicit" / "library" / "faults"
    assert repo.applications == tmp_path / "explicit" / "library" / "applications"
    assert repo.scenarios == tmp_path / "explicit" / "library" / "scenarios"
    assert repo.schemas == tmp_path / "explicit" / "schemas" / "json"
    assert repo.documentation == tmp_path / "explicit" / "documentation" / "library"
    assert repo.ansible_project == tmp_path / "explicit" / "project"
    assert repo.group_vars == tmp_path / "explicit" / "inventory" / "group_vars"


def test_repository_path_env_var_is_read_on_every_access(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = ITBenchRepository()

    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path / "a"))
    first = repo.root
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path / "b"))

    assert first != repo.root


def test_default_is_source_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ITBENCH_REPOSITORY_PATH", raising=False)

    repo = ITBenchRepository()

    assert repo.ansible_project.is_dir()
    assert repo.group_vars.is_dir()
    assert repo.tools_defaults.is_dir()
    assert repo.applications_defaults.is_dir()
    assert repo.faults.is_dir()
    assert repo.applications.is_dir()
    assert repo.scenarios.is_dir()


def test_library_follows_repository_path_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path))

    assert ITBenchRepository().library == tmp_path.resolve() / "library"


def test_root_defaults_to_the_directory_containing_src(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ITBENCH_REPOSITORY_PATH", raising=False)

    assert ITBenchRepository().root == Path(__file__).resolve().parents[2]


def test_ansible_config_and_role_paths(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)

    assert repo.ansible_config == tmp_path / "ansible.cfg"
    assert repo.inventory == tmp_path / "inventory"
    assert repo.faults_role_tasks == tmp_path / "project" / "roles" / "faults" / "tasks"
    assert repo.group_vars_file("all", "aws") == tmp_path / "inventory" / "group_vars" / "all" / "aws.yaml"


def test_write_group_vars_creates_file_and_parents(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    target = repo.write_group_vars("all", "aws", "---\naws_region: us-east-1\n")

    assert target == tmp_path / "inventory" / "group_vars" / "all" / "aws.yaml"
    assert target.read_text(encoding="utf-8") == "---\naws_region: us-east-1\n"


def test_scenario_ids_are_numeric_and_ordered(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    for name in ("10", "2", "notes"):
        (tmp_path / "library" / "scenarios" / name).mkdir(parents=True)
    (tmp_path / "library" / "scenarios" / "3").write_text("a file", encoding="utf-8")

    assert repo.scenario_ids() == [2, 10]
    assert repo.contains_scenario(10)
    assert not repo.contains_scenario(3)


def test_scenario_ids_are_empty_without_a_library(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)

    assert repo.scenario_ids() == []
    assert repo.next_available_scenario_id() == 1


def test_next_available_scenario_id_follows_the_highest(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    for name in ("1", "3"):
        (tmp_path / "library" / "scenarios" / name).mkdir(parents=True)

    assert repo.next_available_scenario_id() == 4


def test_scenario_files_are_none_when_missing(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    (tmp_path / "library" / "scenarios" / "1").mkdir(parents=True)

    assert repo.scenario_directory(2) is None
    assert repo.scenario_file(2) is None
    assert repo.scenario_directory(1) == tmp_path / "library" / "scenarios" / "1"
    assert repo.scenario_file(1) is None
    assert repo.scenario_extra_variables_file(1) is None


def test_scenario_files_are_returned_when_present(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    directory = tmp_path / "library" / "scenarios" / "1"
    directory.mkdir(parents=True)
    (directory / "scenario.yaml").write_text("a: 1\n", encoding="utf-8")
    (directory / "extra_variables.yaml").write_text("b: 2\n", encoding="utf-8")

    assert repo.scenario_file(1) == directory / "scenario.yaml"
    assert repo.scenario_extra_variables_file(1) == directory / "extra_variables.yaml"


def test_add_scenario_writes_the_next_scenario(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    (tmp_path / "library" / "scenarios" / "4").mkdir(parents=True)

    scenario_id, path = repo.add_scenario("a: 1\n")

    assert scenario_id == 5
    assert path == tmp_path / "library" / "scenarios" / "5" / "scenario.yaml"
    assert path.read_text(encoding="utf-8") == "a: 1\n"


def test_add_scenario_extra_variables_writes_into_the_scenario(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)

    path = repo.add_scenario_extra_variables(7, "b: 2\n")

    assert path == tmp_path / "library" / "scenarios" / "7" / "extra_variables.yaml"
    assert path.read_text(encoding="utf-8") == "b: 2\n"


def test_fault_files_use_the_fault_id(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)

    assert repo.fault_file("my-fault") == tmp_path / "library" / "faults" / "my-fault.yaml"
    assert repo.fault_task_file("my-fault") == repo.faults_role_tasks / "inject_my_fault.yaml"


def test_add_fault_replaces_an_existing_fault(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    repo.add_fault("my-fault", "old\n")

    path = repo.add_fault("my-fault", "new\n")

    assert path.read_text(encoding="utf-8") == "new\n"


def test_add_fault_task_keeps_an_existing_task(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    repo.add_fault_task("my-fault", "first\n")

    path = repo.add_fault_task("my-fault", "second\n")

    assert path.read_text(encoding="utf-8") == "first\n"
