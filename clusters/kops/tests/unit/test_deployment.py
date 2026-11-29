"""Tests for the deployment: cluster names and sizes, the targets, and the settings read from the environment."""

import dataclasses

import pytest

from itbench_kops import aws
from itbench_kops.deployment import ClusterRole, Deployment, Target
from itbench_kops.errors import ConfigError

ENVIRON = {"ITBENCH_CLUSTER_BUCKET": "itbench-dev"}


def test_orchestrator_comes_first_then_numbered_environments(deployment: Deployment) -> None:
    specs = deployment.cluster_specs()

    assert [spec.name for spec in specs] == [
        "itbench-dev-stack-orchestrator-aws.k8s.local",
        "itbench-dev-stack-environment-1-aws.k8s.local",
        "itbench-dev-stack-environment-2-aws.k8s.local",
        "itbench-dev-stack-environment-3-aws.k8s.local",
    ]
    assert [spec.role for spec in specs] == [ClusterRole.ORCHESTRATOR, *[ClusterRole.ENVIRONMENT] * 3]


def test_every_role_has_its_own_fixed_size(deployment: Deployment) -> None:
    orchestrator, environment, *_ = deployment.cluster_specs()

    assert orchestrator.control_plane_instance_types == ("m8i.large", "m7i.large", "m6i.large")
    assert orchestrator.worker_instance_types == ("t3a.large", "t3.large")
    assert orchestrator.workers == 2
    assert environment.control_plane_instance_types == ("m8i.xlarge", "m7i.xlarge", "m6i.xlarge")
    assert environment.worker_instance_types == ("m8i.2xlarge", "m7i.2xlarge", "m6i.2xlarge")
    assert environment.workers == 3


def test_the_sizes_come_from_the_aws_module(deployment: Deployment) -> None:
    orchestrator, environment, *_ = deployment.cluster_specs()

    assert orchestrator.worker_instance_types == aws.ORCHESTRATOR_WORKER_INSTANCE_TYPES
    assert environment.worker_instance_types == aws.ENVIRONMENT_WORKER_INSTANCE_TYPES


def test_the_short_name_has_no_cloud_suffix(deployment: Deployment) -> None:
    assert [spec.short_name for spec in deployment.cluster_specs()] == [
        "itbench-dev-stack-orchestrator",
        "itbench-dev-stack-environment-1",
        "itbench-dev-stack-environment-2",
        "itbench-dev-stack-environment-3",
    ]


def test_every_cluster_is_labelled_with_its_owner_and_short_name(deployment: Deployment) -> None:
    owner = "arn:aws:sts::123456789012:assumed-role/Dev/you@example.com"

    labels = deployment.cluster_specs()[2].cloud_labels(owner)

    assert labels == f"itbench:owner={owner},itbench:name=itbench-dev-stack-environment-2"


def test_an_owner_with_odd_characters_cannot_break_the_labels(deployment: Deployment) -> None:
    labels = deployment.cluster_specs()[0].cloud_labels("Jane, O'Neil <jane@example.com>")

    assert labels == "itbench:owner=Jane__O_Neil__jane@example.com_,itbench:name=itbench-dev-stack-orchestrator"
    assert labels.count(",") == 1


def test_a_standalone_environment_is_one_cluster() -> None:
    deployment = Deployment.from_environment(Target.ENVIRONMENT_CLUSTER, ENVIRON)

    assert [spec.role for spec in deployment.cluster_specs()] == [ClusterRole.ENVIRONMENT]


def test_a_standalone_orchestrator_is_one_cluster() -> None:
    deployment = Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, ENVIRON)

    assert [spec.role for spec in deployment.cluster_specs()] == [ClusterRole.ORCHESTRATOR]


def test_standalone_clusters_do_not_have_stack_in_their_names() -> None:
    environment = Deployment.from_environment(Target.ENVIRONMENT_CLUSTER, ENVIRON)
    orchestrator = Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, ENVIRON)

    assert [spec.name for spec in environment.cluster_specs()] == ["itbench-dev-environment-1-aws.k8s.local"]
    assert [spec.name for spec in orchestrator.cluster_specs()] == ["itbench-dev-orchestrator-aws.k8s.local"]


def test_a_stack_never_shares_a_cluster_name_with_a_standalone_cluster() -> None:
    stack = Deployment.from_environment(Target.ENVIRONMENT_ORCHESTRATOR_STACK, ENVIRON)
    standalone = [
        *Deployment.from_environment(Target.ENVIRONMENT_CLUSTER, ENVIRON).cluster_specs(),
        *Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, ENVIRON).cluster_specs(),
    ]

    assert {spec.name for spec in stack.cluster_specs()}.isdisjoint(spec.name for spec in standalone)


def test_a_stack_is_an_orchestrator_and_four_environments_by_default() -> None:
    deployment = Deployment.from_environment(Target.ENVIRONMENT_ORCHESTRATOR_STACK, ENVIRON)

    roles = [spec.role for spec in deployment.cluster_specs()]
    assert roles == [ClusterRole.ORCHESTRATOR, *[ClusterRole.ENVIRONMENT] * 4]


def test_the_number_of_environments_in_a_stack_is_configurable() -> None:
    environ = {**ENVIRON, "ITBENCH_CLUSTER_ENVIRONMENTS": "2"}

    deployment = Deployment.from_environment(Target.ENVIRONMENT_ORCHESTRATOR_STACK, environ)

    assert len(deployment.cluster_specs()) == 3


def test_the_defaults_apply_when_nothing_is_set() -> None:
    deployment = Deployment.from_environment(Target.ENVIRONMENT_ORCHESTRATOR_STACK, ENVIRON)

    assert deployment.name_prefix == "itbench-dev-stack"
    assert deployment.parallelism == 5
    assert deployment.region == "us-east-1"
    assert deployment.kubernetes_version is None
    assert deployment.zone is None


def test_settings_come_from_the_environment() -> None:
    environ = {
        **ENVIRON,
        "AWS_REGION": "eu-west-1",
        "ITBENCH_CLUSTER_KUBERNETES_VERSION": "1.33.0",
        "ITBENCH_CLUSTER_NAME_PREFIX": "demo",
        "ITBENCH_CLUSTER_PARALLELISM": "2",
        "ITBENCH_CLUSTER_ZONE": "eu-west-1b",
    }

    deployment = Deployment.from_environment(Target.ENVIRONMENT_ORCHESTRATOR_STACK, environ)

    assert deployment.kubernetes_version == "1.33.0"
    assert deployment.name_prefix == "demo-stack"
    assert deployment.parallelism == 2
    assert deployment.region == "eu-west-1"
    assert deployment.zone == "eu-west-1b"


def test_the_region_falls_back_to_the_one_aws_is_configured_with(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aws, "configured_region", lambda: "ap-south-1")

    assert Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, ENVIRON).region == "ap-south-1"


def test_aws_region_wins_over_the_configured_region(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aws, "configured_region", lambda: "ap-south-1")
    environ = {**ENVIRON, "AWS_REGION": "eu-west-1"}

    assert Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, environ).region == "eu-west-1"


def test_no_region_anywhere_is_a_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aws, "configured_region", lambda: None)

    with pytest.raises(ConfigError, match=r"No AWS region is set.*AWS_REGION.*aws configure"):
        Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, ENVIRON)


def test_the_bucket_is_required() -> None:
    with pytest.raises(ConfigError, match="ITBENCH_CLUSTER_BUCKET is not set"):
        Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, {})


@pytest.mark.parametrize(
    ("name", "value"), [("ITBENCH_CLUSTER_PARALLELISM", "0"), ("ITBENCH_CLUSTER_ENVIRONMENTS", "-1")]
)
def test_numbers_below_their_minimum_are_rejected(name: str, value: str) -> None:
    with pytest.raises(ConfigError, match=f"{name} must be at least"):
        Deployment.from_environment(Target.ENVIRONMENT_ORCHESTRATOR_STACK, {**ENVIRON, name: value})


def test_numbers_must_be_integers() -> None:
    with pytest.raises(ConfigError, match="ITBENCH_CLUSTER_PARALLELISM must be an integer, got 'many'"):
        Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, {**ENVIRON, "ITBENCH_CLUSTER_PARALLELISM": "many"})


def test_the_state_store_is_the_bucket_as_an_s3_url(deployment: Deployment) -> None:
    assert dataclasses.replace(deployment, bucket="my-bucket.v2").state_store == "s3://my-bucket.v2"


def test_a_state_store_in_the_shell_is_ignored() -> None:
    environ = {**ENVIRON, "KOPS_STATE_STORE": "s3://somewhere-else"}

    deployment = Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, environ)

    assert deployment.state_store == "s3://itbench-dev"


@pytest.mark.parametrize(
    "bucket",
    ["s3://itbench-dev", "itbench-dev/prefix", "ab", "Itbench-Dev", "-itbench", "itbench-", "itbench_dev", "a" * 64],
)
def test_the_bucket_must_be_a_bucket_name(bucket: str) -> None:
    with pytest.raises(ConfigError, match="must be an S3 bucket name"):
        Deployment.from_environment(Target.ORCHESTRATOR_CLUSTER, {"ITBENCH_CLUSTER_BUCKET": bucket})


def test_deployments_are_immutable(deployment: Deployment) -> None:
    with pytest.raises(AttributeError):
        deployment.region = "eu-west-1"  # type: ignore[misc]
