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


def test_read_group_vars_returns_the_variables(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    repo.write_group_vars("storage", "s3", "---\nstorage_s3_bucket: bucket\n")

    assert repo.read_group_vars("storage", "s3") == {"storage_s3_bucket": "bucket"}


def test_read_group_vars_of_a_missing_or_empty_file_is_empty(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    repo.write_group_vars("all", "empty", "---\n# nothing\n")

    assert repo.read_group_vars("all", "missing") == {}
    assert repo.read_group_vars("all", "empty") == {}


def test_read_defaults_merge_the_yaml_files_in_name_order(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    repo.tools_defaults.mkdir(parents=True)
    (repo.tools_defaults / "a.yaml").write_text("a: 1\nb: 2\n", encoding="utf-8")
    (repo.tools_defaults / "b.yaml").write_text("b: 3\nc: 4\n", encoding="utf-8")
    repo.applications_defaults.mkdir(parents=True)
    (repo.applications_defaults / "main.yaml").write_text("d: 5\n", encoding="utf-8")

    assert repo.read_tools_defaults() == {"a": 1, "b": 3, "c": 4}
    assert repo.read_applications_defaults() == {"d": 5}


def test_read_defaults_of_a_missing_directory_are_empty(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)

    assert repo.read_tools_defaults() == {}
    assert repo.read_applications_defaults() == {}


def test_fault_task_files_use_the_fault_id(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)

    assert repo.fault_task_file("my-fault") == repo.faults_role_tasks / "inject_my_fault.yaml"


def test_add_fault_task_keeps_an_existing_task(tmp_path: Path) -> None:
    repo = ITBenchRepository(tmp_path)
    repo.add_fault_task("my-fault", "first\n")

    path = repo.add_fault_task("my-fault", "second\n")

    assert path.read_text(encoding="utf-8") == "first\n"
