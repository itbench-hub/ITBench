"""Tests for the Bank of Anthos base builder (``build_base.py``)."""

import subprocess
import sys

from pathlib import Path

import yaml

from itbench.repository import repository

BUILD_BASE = (
    repository.ansible_project / "roles" / "applications" / "files" / "kustomize" / "bank_of_anthos" / "build_base.py"
)


def _config_map(name: str, value: str = "a") -> dict:
    return {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name}, "data": {"key": value}}


def _write_manifest(path: Path, *documents: dict) -> None:
    path.write_text(yaml.safe_dump_all(documents))


def _build(source: Path, destination: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(BUILD_BASE), str(source), str(destination)],
        capture_output=True,
        check=False,
        text=True,
    )


def test_identical_duplicates_across_files_collapse_to_one_resource(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "base"
    source.mkdir()
    _write_manifest(source / "one.yaml", _config_map("shared"), _config_map("only-one"))
    _write_manifest(source / "two.yaml", _config_map("shared"))

    result = _build(source, destination)

    assert result.returncode == 0, result.stderr
    kustomization = yaml.safe_load((destination / "kustomization.yaml").read_text())
    assert sorted(kustomization["resources"]) == ["configmap-only-one.yaml", "configmap-shared.yaml"]


def test_identical_duplicates_within_one_file_collapse_to_one_resource(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "base"
    source.mkdir()
    _write_manifest(source / "one.yaml", _config_map("shared"), _config_map("shared"))

    result = _build(source, destination)

    assert result.returncode == 0, result.stderr
    kustomization = yaml.safe_load((destination / "kustomization.yaml").read_text())
    assert kustomization["resources"] == ["configmap-shared.yaml"]


def test_differing_duplicates_fail_and_write_nothing(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "base"
    source.mkdir()
    _write_manifest(source / "one.yaml", _config_map("shared", "a"))
    _write_manifest(source / "two.yaml", _config_map("shared", "b"))

    result = _build(source, destination)

    assert result.returncode == 1
    assert "ConfigMap/shared differs between one.yaml and two.yaml" in result.stderr
    assert not destination.exists()
