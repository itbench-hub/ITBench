"""Tests for the ITBench CLI wrapper. The subprocess is a stand-in: nothing here runs mise, uv or itbench."""

import subprocess

from pathlib import Path
from unittest.mock import patch

import pytest

from itbench_kops import paths
from itbench_kops.deployment import ClusterSpec, Deployment
from itbench_kops.errors import ITBenchError
from itbench_kops.itbench import ITBench


def _result(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["mise"], returncode=returncode, stdout=stdout, stderr=stderr)


@pytest.fixture
def itbench(tmp_path: Path) -> ITBench:
    return ITBench(tmp_path)


@pytest.fixture
def spec(deployment: Deployment) -> ClusterSpec:
    return deployment.cluster_specs()[1]


def test_the_repository_is_the_root_of_the_checkout() -> None:
    assert (paths.repository_directory() / "clusters" / "kops").is_dir()
    assert (paths.repository_directory() / "mise.toml").is_file()


def test_itbench_runs_in_the_repository_through_mise(itbench: ITBench, spec: ClusterSpec, tmp_path: Path) -> None:
    kubeconfig = tmp_path / "kubeconfigs" / spec.name

    with patch("subprocess.run", return_value=_result()) as run:
        itbench.configure_environment(spec, kubeconfig)

    assert run.call_args.args[0] == [
        "mise",
        "exec",
        "--",
        "uv",
        "run",
        "--no-dev",
        "itbench",
        "configure",
        "environment",
        "--kubeconfig",
        str(kubeconfig),
    ]
    assert run.call_args.kwargs["cwd"] == tmp_path


def test_the_kops_virtual_environment_is_not_passed_on(
    itbench: ITBench, spec: ClusterSpec, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path / ".venv"))
    monkeypatch.setenv("KOPS_STATE_STORE", "s3://itbench-dev")

    with patch("subprocess.run", return_value=_result()) as run:
        itbench.configure_environment(spec, tmp_path / "kubeconfig")

    env = run.call_args.kwargs["env"]
    assert "VIRTUAL_ENV" not in env
    assert env["KOPS_STATE_STORE"] == "s3://itbench-dev"


def test_a_failure_raises_with_the_tail_of_the_output(itbench: ITBench, spec: ClusterSpec, tmp_path: Path) -> None:
    stderr = "\n".join(f"line {number}" for number in range(40))

    with (
        patch("subprocess.run", return_value=_result(1, stderr=stderr)),
        pytest.raises(ITBenchError, match="line 39") as error,
    ):
        itbench.configure_environment(spec, tmp_path / "kubeconfig")

    assert "configure environment failed (exit 1)" in str(error.value)
    assert "line 0\n" not in str(error.value)


def test_missing_mise_is_explained(itbench: ITBench, spec: ClusterSpec, tmp_path: Path) -> None:
    with (
        patch("subprocess.run", side_effect=FileNotFoundError),
        pytest.raises(ITBenchError, match="'mise' binary was not found"),
    ):
        itbench.configure_environment(spec, tmp_path / "kubeconfig")


def test_a_timeout_is_explained(itbench: ITBench, spec: ClusterSpec, tmp_path: Path) -> None:
    with (
        patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="mise", timeout=1)),
        pytest.raises(ITBenchError, match="Timed out"),
    ):
        itbench.configure_environment(spec, tmp_path / "kubeconfig")
