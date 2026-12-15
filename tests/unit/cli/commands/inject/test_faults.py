"""Tests for the inject faults CLI command."""

import uuid

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from click.testing import CliRunner

from itbench.ansible import AnsiblePlaybookError, AnsibleRunnerInvocation
from itbench.cli.commands.inject.faults import inject_faults
from itbench.repository import ITBenchRepository
from itbench.run import ITBenchRun


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ITBenchRepository:
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(tmp_path))
    return ITBenchRepository(tmp_path)


def _write_scenario(repo: ITBenchRepository, scenario_id: int, fault_groups: int) -> None:
    scenario_dir = repo.library / "scenarios" / str(scenario_id)
    scenario_dir.mkdir(parents=True)
    faults = [
        {
            "injections": [{"id": f"fault-{i}", "args": {}}],
            "waitFor": {
                "preInjection": [{"id": f"pre-{i}", "args": {}}],
                "postInjection": [{"id": f"post-{i}", "args": {}}],
            },
        }
        for i in range(fault_groups)
    ]
    (scenario_dir / "scenario.yaml").write_text(yaml.dump({"faults": faults}), encoding="utf-8")


def test_inject_faults_injects_every_group(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)

    with (
        patch("itbench.cli.commands.inject.faults.repository", repository),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Faults injected successfully" in result.output
    assert mock_run.call_count == 2
    invocations = [c.args[0] for c in mock_run.call_args_list]
    extra_vars = sorted((i.extra_vars for i in invocations), key=lambda ev: ev["injection_tasks"][0]["id"])
    assert extra_vars == [
        {
            "injection_group": i,
            "injection_tasks": [{"id": f"fault-{i}", "args": {}}],
            "pre_injection_tasks": [{"id": f"pre-{i}", "args": {}}],
            "post_injection_tasks": [{"id": f"post-{i}", "args": {}}],
        }
        for i in range(2)
    ]
    for invocation in invocations:
        assert invocation.playbook == "manage_faults.yaml"
        assert invocation.tags == ("inject_faults",)
        assert invocation.kubeconfig == "/kube.conf"


def test_inject_faults_injects_into_the_selected_trial(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)
    run_id = uuid.uuid4()

    with (
        patch("itbench.cli.commands.inject.faults.repository", repository),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = CliRunner().invoke(
            inject_faults,
            ["--run", str(run_id), "--scenario", "5", "--trial", "3", "--kubeconfig", "/kube.conf"],
        )

    assert result.exit_code == 0
    assert [c.args[0].trial for c in mock_run.call_args_list] == [ITBenchRun(run_id, 5).trial(3)] * 2


def test_inject_faults_reads_the_trial_from_the_environment(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)
    run_id = uuid.uuid4()
    env = {"ITBENCH_RUN_ID": str(run_id), "ITBENCH_SCENARIO": "5", "ITBENCH_TRIAL": "2", "KUBECONFIG": "/kube.conf"}

    with (
        patch("itbench.cli.commands.inject.faults.repository", repository),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = CliRunner().invoke(inject_faults, [], env=env)

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].trial == ITBenchRun(run_id, 5).trial(2)


def test_inject_faults_defaults_missing_wait_for(repository: ITBenchRepository) -> None:
    scenario_dir = repository.library / "scenarios" / "5"
    scenario_dir.mkdir(parents=True)
    (scenario_dir / "scenario.yaml").write_text(yaml.dump({"faults": [{}]}), encoding="utf-8")

    with (
        patch("itbench.cli.commands.inject.faults.repository", repository),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].extra_vars == {
        "injection_group": 0,
        "injection_tasks": [],
        "pre_injection_tasks": [],
        "post_injection_tasks": [],
    }


def test_inject_faults_reports_failed_group(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)
    error = AnsiblePlaybookError("manage_faults.yaml", 2, repository.root)

    def run(self: AnsibleRunnerInvocation, verbose: bool = False) -> None:
        if self.extra_vars["injection_tasks"][0]["id"] == "fault-1":
            raise error

    with (
        patch("itbench.cli.commands.inject.faults.repository", repository),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=run),
    ):
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Fault group 1 failed" in result.output
    assert "Fault group 0 failed" not in result.output


def test_inject_faults_unknown_scenario(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)

    with (
        patch("itbench.cli.commands.inject.faults.repository", repository),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = CliRunner().invoke(inject_faults, ["--scenario", "99", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "not found" in result.output
    mock_run.assert_not_called()


def test_inject_faults_scenario_without_faults(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=0)

    with (
        patch("itbench.cli.commands.inject.faults.repository", repository),
        patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run,
    ):
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "does not define any faults" in result.output
    mock_run.assert_not_called()


@pytest.mark.parametrize("args", [["--kubeconfig", "/kube.conf"], ["--scenario", "63"]])
def test_inject_faults_requires_scenario_and_kubeconfig(args: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBECONFIG", raising=False)

    result = CliRunner().invoke(inject_faults, args)

    assert result.exit_code == 2
