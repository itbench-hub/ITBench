"""Tests for the inject faults CLI command."""

import uuid

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from click.testing import CliRunner

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.commands.inject.faults import inject_faults
from itbench.repository import ITBenchRepository
from itbench.run import ITBenchRun

_FAULTS = ["scaled-to-zero-kubernetes-workload", "corrupted-kubernetes-secret-credentials"]


@pytest.fixture
def repository(library_root: Path) -> ITBenchRepository:
    return ITBenchRepository(library_root)


def _write_scenario(repo: ITBenchRepository, scenario_id: int, fault_groups: int) -> None:
    scenario_dir = repo.library / "scenarios" / str(scenario_id)
    scenario_dir.mkdir(parents=True)
    faults = [
        {
            "injections": [{"id": _FAULTS[i]}],
            "waitFor": {
                "preInjection": [{"id": "pause-execution", "seconds": i + 1}],
                "postInjection": [{"id": "pause-execution", "seconds": i + 11}],
            },
        }
        for i in range(fault_groups)
    ]
    (scenario_dir / "scenario.yaml").write_text(yaml.dump({"environment": {}, "faults": faults}), encoding="utf-8")


def test_inject_faults_injects_every_group(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "Faults injected successfully" in result.output
    assert mock_run.call_count == 2
    invocations = [c.args[0] for c in mock_run.call_args_list]
    extra_vars = sorted((i.extra_vars for i in invocations), key=lambda ev: ev["injection_group"])
    assert extra_vars == [
        {
            "injection_group": i,
            "injection_tasks": [{"id": _FAULTS[i]}],
            "pre_injection_tasks": [{"id": "pause-execution", "seconds": i + 1}],
            "post_injection_tasks": [{"id": "pause-execution", "seconds": i + 11}],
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

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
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

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, [], env=env)

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].trial == ITBenchRun(run_id, 5).trial(2)


def test_inject_faults_defaults_missing_wait_for(repository: ITBenchRepository) -> None:
    scenario_dir = repository.library / "scenarios" / "5"
    scenario_dir.mkdir(parents=True)
    scenario = {"environment": {}, "faults": [{"injections": [{"id": _FAULTS[0]}]}]}
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].extra_vars == {
        "injection_group": 0,
        "injection_tasks": [{"id": _FAULTS[0]}],
        "pre_injection_tasks": [],
        "post_injection_tasks": [],
    }


def test_inject_faults_resolves_the_targets_of_the_scenario(repository: ITBenchRepository) -> None:
    scenario_dir = repository.library / "scenarios" / "5"
    scenario_dir.mkdir(parents=True)
    target = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}}
    scenario = {
        "environment": {"applications": [{"id": "opentelemetry-demo"}]},
        "faults": [{"injections": [{"id": _FAULTS[0], "targets": [target]}]}],
    }
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")
    (scenario_dir / "extra_variables.yaml").write_text(
        yaml.dump({"applications_opentelemetry_demo_namespace": "custom"}), encoding="utf-8"
    )

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert mock_run.call_args.args[0].extra_vars["injection_tasks"] == [
        {
            "id": _FAULTS[0],
            "targets": [
                {"kubernetes": {"apiVersion": "apps/v1", "kind": "Deployment", "name": "email", "namespace": "custom"}}
            ],
        }
    ]


def test_inject_faults_reports_a_target_that_cannot_be_resolved(repository: ITBenchRepository) -> None:
    scenario_dir = repository.library / "scenarios" / "5"
    scenario_dir.mkdir(parents=True)
    target = {"application": "opentelemetry-demo", "kubernetes": {"kind": "Deployment", "name": "email"}}
    scenario = {"environment": {}, "faults": [{"injections": [{"id": _FAULTS[0], "targets": [target]}]}]}
    (scenario_dir / "scenario.yaml").write_text(yaml.dump(scenario), encoding="utf-8")

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "declared in the scenario" in result.output
    mock_run.assert_not_called()


def test_inject_faults_reports_failed_group(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=2)
    error = AnsibleRunnerInvocationError("manage_faults.yaml", 2, repository.root)

    def run(self: AnsibleRunnerInvocation, verbose: bool = False) -> None:
        if self.extra_vars["injection_group"] == 1:
            raise error

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True, side_effect=run):
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "Fault group 1 failed" in result.output
    assert "Fault group 0 failed" not in result.output


def test_inject_faults_unknown_scenario(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=1)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "99", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 1
    assert "not found" in result.output
    mock_run.assert_not_called()


def test_inject_faults_scenario_without_faults(repository: ITBenchRepository) -> None:
    _write_scenario(repository, 5, fault_groups=0)

    with patch.object(AnsibleRunnerInvocation, "run", autospec=True) as mock_run:
        result = CliRunner().invoke(inject_faults, ["--scenario", "5", "--kubeconfig", "/kube.conf"])

    assert result.exit_code == 0
    assert "nothing to inject" in result.output
    mock_run.assert_not_called()


@pytest.mark.parametrize("args", [["--kubeconfig", "/kube.conf"], ["--scenario", "63"]])
def test_inject_faults_requires_scenario_and_kubeconfig(args: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBECONFIG", raising=False)

    result = CliRunner().invoke(inject_faults, args)

    assert result.exit_code == 2
