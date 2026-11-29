"""Tests for the kOps client: the create arguments, state store handling and the per-cluster sequences."""

import json
import logging
import subprocess
import threading

from pathlib import Path
from unittest.mock import patch

import pytest

from itbench_kops import kops_client
from itbench_kops.deployment import Deployment
from itbench_kops.errors import KOpsError
from itbench_kops.kops_client import KOps
from itbench_kops.log import ClusterLogger

OWNER = "arn:aws:sts::123456789012:assumed-role/Dev/you@example.com"


def _result(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["kops"], returncode=returncode, stdout=stdout, stderr=stderr)


@pytest.fixture
def kops(tmp_path: Path) -> KOps:
    return KOps("s3://itbench-dev", tmp_path)


def test_kubeconfig_is_named_after_the_cluster(kops: KOps, deployment: Deployment, tmp_path: Path) -> None:
    spec = deployment.cluster_specs()[1]

    assert kops.kubeconfig_path(spec) == tmp_path / spec.name


def test_create_arguments_describe_the_cluster(kops: KOps, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[1]

    args = kops.create_arguments(spec, "us-east-1a", OWNER)

    assert args[:3] == ["create", "cluster", spec.name]
    assert args[args.index("--cloud") + 1] == "aws"
    assert args[args.index("--zones") + 1] == "us-east-1a"
    assert args[args.index("--node-size") + 1] == "m8i.2xlarge,m7i.2xlarge,m6i.2xlarge"
    assert args[args.index("--node-count") + 1] == "3"
    assert args[args.index("--control-plane-size") + 1] == "m8i.xlarge,m7i.xlarge,m6i.xlarge"
    assert args[args.index("--networking") + 1] == "cilium"
    assert args[-3:] == ["--dry-run", "-o", "yaml"]


def test_the_orchestrator_has_its_own_smaller_sizes(kops: KOps, deployment: Deployment) -> None:
    args = kops.create_arguments(deployment.cluster_specs()[0], "us-east-1a", OWNER)

    assert args[args.index("--node-size") + 1] == "t3a.large,t3.large"
    assert args[args.index("--node-count") + 1] == "2"
    assert args[args.index("--control-plane-size") + 1] == "m8i.large,m7i.large,m6i.large"


def test_create_arguments_carry_the_cilium_settings(kops: KOps, deployment: Deployment) -> None:
    args = kops.create_arguments(deployment.cluster_specs()[0], "us-east-1a", OWNER)

    settings = [args[index + 1] for index, value in enumerate(args) if value == "--set"]
    assert settings == list(kops_client.CILIUM_SETTINGS)


def test_the_kubernetes_version_is_only_passed_when_set(kops: KOps, tmp_path: Path, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[0]
    pinned = KOps("s3://itbench-dev", tmp_path, "1.33.0")

    assert "--kubernetes-version" not in kops.create_arguments(spec, "us-east-1a", OWNER)
    args = pinned.create_arguments(spec, "us-east-1a", OWNER)
    assert args[args.index("--kubernetes-version") + 1] == "1.33.0"


def test_every_cluster_is_labelled_with_its_owner_and_short_name(kops: KOps, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[2]

    args = kops.create_arguments(spec, "us-east-1a", OWNER)

    labels = args[args.index("--cloud-labels") + 1]
    assert labels == f"itbench:owner={OWNER},itbench:name=itbench-dev-stack-environment-2"


def test_kops_gets_the_state_store_through_its_environment(kops: KOps) -> None:
    with patch("subprocess.run", return_value=_result()) as run:
        kops._run(["version"])

    assert run.call_args.args[0] == ["kops", "version"]
    assert run.call_args.kwargs["env"]["KOPS_STATE_STORE"] == "s3://itbench-dev"


def test_the_state_store_is_never_passed_as_an_argument(kops: KOps) -> None:
    with patch("subprocess.run", return_value=_result()) as run:
        kops.list_clusters()

    assert "--state" not in run.call_args.args[0]


def test_missing_kops_binary_is_explained(kops: KOps) -> None:
    with (
        patch("subprocess.run", side_effect=FileNotFoundError),
        pytest.raises(KOpsError, match="'kops' binary was not found"),
    ):
        kops.list_clusters()


def test_a_kops_timeout_is_explained(kops: KOps) -> None:
    with (
        patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="kops", timeout=1)),
        pytest.raises(KOpsError, match="Timed out"),
    ):
        kops._check(["update", "cluster"], timeout=1)


def test_a_failure_raises_with_the_tail_of_the_output(kops: KOps) -> None:
    stderr = "\n".join(f"line {number}" for number in range(40))

    with (
        patch("subprocess.run", return_value=_result(1, stderr=stderr)),
        pytest.raises(KOpsError, match="line 39") as error,
    ):
        kops._check(["validate", "cluster"])

    assert "line 0\n" not in str(error.value)


def test_the_existing_clusters_are_read_from_the_state_store(kops: KOps) -> None:
    output = json.dumps([{"metadata": {"name": "a.k8s.local"}}, {"metadata": {"name": "b.k8s.local"}}])

    with patch("subprocess.run", return_value=_result(stdout=output)) as run:
        assert kops.list_clusters() == {"a.k8s.local", "b.k8s.local"}

    assert run.call_args.args[0] == ["kops", "get", "clusters", "-o", "json"]


@pytest.mark.parametrize("output", ["", "\n", "[]"])
def test_an_empty_state_store_has_no_clusters(kops: KOps, output: str) -> None:
    with patch("subprocess.run", return_value=_result(stdout=output)):
        assert kops.list_clusters() == set()


def test_an_empty_state_store_that_kops_reports_as_a_failure_has_no_clusters(kops: KOps) -> None:
    with patch("subprocess.run", return_value=_result(1, stderr="Error: no clusters found")):
        assert kops.list_clusters() == set()


def test_a_failing_listing_is_an_error_not_an_empty_list(kops: KOps) -> None:
    with (
        patch("subprocess.run", return_value=_result(1, stderr="AccessDenied")),
        pytest.raises(KOpsError, match="AccessDenied"),
    ):
        kops.list_clusters()


@pytest.mark.parametrize("output", ["not json", '{"metadata": {}}', '[{"kind": "Cluster"}]'])
def test_an_unreadable_listing_is_an_error(kops: KOps, output: str) -> None:
    with (
        patch("subprocess.run", return_value=_result(stdout=output)),
        pytest.raises(KOpsError, match="Could not read the output of kops get clusters"),
    ):
        kops.list_clusters()


def test_delete_runs_kops_delete_and_nothing_else(kops: KOps, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[0]

    with patch("subprocess.run", return_value=_result()) as run:
        kops.delete(spec)

    assert run.call_args.args[0] == ["kops", "delete", "cluster", "--name", spec.name, "--yes", "--wait", "5m"]


def test_delete_raises_on_errors(kops: KOps, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[0]

    with (
        patch("subprocess.run", return_value=_result(1, stderr="AccessDenied")),
        pytest.raises(KOpsError, match="AccessDenied"),
    ):
        kops.delete(spec)


def test_create_runs_the_steps_in_order(kops: KOps, deployment: Deployment, tmp_path: Path) -> None:
    spec = deployment.cluster_specs()[0]
    manifest = "kind: Cluster\nmetadata:\n  name: x\nspec: {}\n"

    with patch("subprocess.run", side_effect=[_result(stdout=manifest), *[_result()] * 4]) as run:
        kops.create(spec, "us-east-1a", OWNER, exists=False)

    steps = [call.args[0][1:3] for call in run.call_args_list]
    assert steps == [
        ["create", "cluster"],
        ["create", "-f"],
        ["update", "cluster"],
        ["validate", "cluster"],
        ["export", "kubecfg"],
    ]
    assert run.call_args_list[1].kwargs["input"] == manifest
    assert run.call_args_list[4].args[0][-1] == str(tmp_path / spec.name)


def test_an_existing_cluster_is_updated_not_created_again(kops: KOps, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[0]

    with patch("subprocess.run", return_value=_result()) as run:
        kops.create(spec, "us-east-1a", OWNER, exists=True)

    steps = [call.args[0][1:3] for call in run.call_args_list]
    assert steps == [["update", "cluster"], ["validate", "cluster"], ["export", "kubecfg"]]


def test_create_stops_at_the_first_failing_step(kops: KOps, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[0]

    with (
        patch("subprocess.run", return_value=_result(1, stderr="InvalidParameter")) as run,
        pytest.raises(KOpsError, match="InvalidParameter"),
    ):
        kops.create(spec, "us-east-1a", OWNER, exists=False)

    assert run.call_count == 1


def test_exporting_creates_the_kubeconfig_directory(tmp_path: Path, deployment: Deployment) -> None:
    spec = deployment.cluster_specs()[0]
    directory = tmp_path / "kubeconfigs"

    with patch("subprocess.run", return_value=_result()):
        KOps("s3://itbench-dev", directory).export_kubeconfig(spec)

    assert directory.is_dir()


def test_a_slow_step_logs_a_heartbeat(caplog: pytest.LogCaptureFixture) -> None:
    logger = ClusterLogger("c")

    with caplog.at_level(logging.INFO), kops_client.heartbeat(logger, "still building", interval=0.01):
        threading.Event().wait(0.1)

    assert any("[c] still building" in record.getMessage() for record in caplog.records)
