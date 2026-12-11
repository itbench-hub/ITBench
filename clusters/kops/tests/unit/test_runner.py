"""Tests for the runner. The AWS account, the bucket, kOps and the quota check are stand-ins: nothing here runs them."""

import logging

from dataclasses import replace
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from itbench_kops.aws import AWS, GuardDutyResources, S3Bucket
from itbench_kops.deployment import ClusterRole, ClusterSpec, Deployment
from itbench_kops.errors import AWSError, ITBenchError, KOpsError
from itbench_kops.itbench import ITBench
from itbench_kops.kops_client import KOps
from itbench_kops.quotas import QuotaCheck
from itbench_kops.runner import Runner

OWNER = "arn:aws:sts::123456789012:assumed-role/Dev/you@example.com"
ZONE = "us-east-1a"


@pytest.fixture
def runner(deployment: Deployment) -> Runner:
    """A runner for a stack, in an account whose bucket exists and holds no clusters yet."""
    account = create_autospec(AWS, instance=True)
    account.caller_arn.return_value = OWNER
    account.resolve_zone.return_value = ZONE
    bucket = create_autospec(S3Bucket, instance=True)
    bucket.exists.return_value = True
    kops_client = create_autospec(KOps, instance=True)
    kops_client.list_clusters.return_value = set()
    kops_client.kubeconfig_path.side_effect = lambda spec: Path("kubeconfigs") / spec.name
    return Runner(
        deployment,
        account=account,
        bucket=bucket,
        itbench=create_autospec(ITBench, instance=True),
        kops_client=kops_client,
        quotas=create_autospec(QuotaCheck, instance=True),
    )


def _names(mock_calls: list) -> set[str]:
    """The names of the clusters a kops action was called for. The pool runs them in no fixed order."""
    return {call.args[0].name for call in mock_calls}


def test_a_runner_builds_what_it_is_not_given(deployment: Deployment) -> None:
    runner = Runner(deployment)

    assert runner.account.region == "us-east-1"
    assert runner.bucket.name == "itbench-dev"
    assert runner.kops_client.state_store == "s3://itbench-dev"


def test_create_makes_every_cluster_and_succeeds(runner: Runner) -> None:
    specs = runner.deployment.cluster_specs()

    assert runner.create() == 0

    assert _names(runner.kops_client.create.call_args_list) == {spec.name for spec in specs}
    for call in runner.kops_client.create.call_args_list:
        assert call.args[1:] == (ZONE, OWNER)
        assert call.kwargs == {"exists": False}


def test_the_zone_is_resolved_from_the_deployment(runner: Runner) -> None:
    runner.create()

    runner.account.resolve_zone.assert_called_once_with(None)


def test_clusters_that_exist_are_continued_not_created_again(runner: Runner) -> None:
    specs = runner.deployment.cluster_specs()
    runner.kops_client.list_clusters.return_value = {specs[0].name}

    assert runner.create() == 0

    exists = {call.args[0].name: call.kwargs["exists"] for call in runner.kops_client.create.call_args_list}
    assert exists == {specs[0].name: True, **{spec.name: False for spec in specs[1:]}}


def test_only_the_new_clusters_are_checked_against_the_quotas(runner: Runner) -> None:
    specs = runner.deployment.cluster_specs()
    runner.kops_client.list_clusters.return_value = {specs[0].name}

    runner.create()

    runner.quotas.preflight.assert_called_once_with(specs[1:])


def test_without_a_bucket_nothing_exists_yet(runner: Runner) -> None:
    runner.bucket.exists.return_value = False

    runner.create()

    runner.kops_client.list_clusters.assert_not_called()
    runner.quotas.preflight.assert_called_once_with(runner.deployment.cluster_specs())


def test_the_bucket_is_created_only_after_the_quotas_pass(runner: Runner) -> None:
    order: list[str] = []
    runner.quotas.preflight.side_effect = lambda specs: order.append("preflight")
    runner.bucket.create.side_effect = lambda: order.append("bucket")

    runner.create()

    assert order == ["preflight", "bucket"]


def test_a_quota_shortfall_creates_nothing(runner: Runner) -> None:
    runner.quotas.preflight.side_effect = AWSError("no room")

    with pytest.raises(AWSError, match="no room"):
        runner.create()

    runner.bucket.create.assert_not_called()
    runner.kops_client.create.assert_not_called()


def test_one_failing_cluster_does_not_stop_the_others(runner: Runner, caplog: pytest.LogCaptureFixture) -> None:
    failing = runner.deployment.cluster_specs()[2].name

    def create(spec: ClusterSpec, zone: str, owner: str, *, exists: bool) -> None:
        if spec.name == failing:
            raise KOpsError("validation timed out")

    runner.kops_client.create.side_effect = create

    with caplog.at_level(logging.ERROR):
        assert runner.create() == 1

    assert runner.kops_client.create.call_count == 4
    assert "1 of 4 cluster(s) failed" in caplog.text
    assert failing in caplog.text
    assert "validation timed out" in caplog.text


def test_every_environment_cluster_is_configured_but_the_orchestrator_is_not(runner: Runner) -> None:
    specs = runner.deployment.cluster_specs()

    assert runner.create() == 0

    configured = {call.args[0].name: call.args[1] for call in runner.itbench.configure_environment.call_args_list}
    environments = [spec for spec in specs if spec.role is ClusterRole.ENVIRONMENT]
    assert configured == {spec.name: Path("kubeconfigs") / spec.name for spec in environments}
    assert len(configured) == 3


def test_a_cluster_is_configured_after_it_is_created(runner: Runner) -> None:
    order: list[str] = []
    runner.kops_client.create.side_effect = lambda *args, **kwargs: order.append("create")
    runner.itbench.configure_environment.side_effect = lambda *args: order.append("configure")

    runner.deployment = replace(runner.deployment, environments=1, orchestrator=False)
    runner.create()

    assert order == ["create", "configure"]


def test_a_cluster_that_fails_to_create_is_not_configured(runner: Runner) -> None:
    runner.kops_client.create.side_effect = KOpsError("validation timed out")

    assert runner.create() == 1

    runner.itbench.configure_environment.assert_not_called()


def test_a_failing_configure_is_reported_for_its_cluster(runner: Runner, caplog: pytest.LogCaptureFixture) -> None:
    runner.itbench.configure_environment.side_effect = ITBenchError("Insufficient number of worker nodes")

    with caplog.at_level(logging.ERROR):
        assert runner.create() == 1

    assert "3 of 4 cluster(s) failed" in caplog.text
    assert "Insufficient number of worker nodes" in caplog.text


def test_delete_removes_the_clusters_that_exist(runner: Runner, caplog: pytest.LogCaptureFixture) -> None:
    specs = runner.deployment.cluster_specs()
    runner.kops_client.list_clusters.return_value = {specs[0].name, specs[1].name}

    with caplog.at_level(logging.INFO):
        assert runner.delete() == 0

    runner.bucket.require.assert_called_once_with()
    assert _names(runner.kops_client.delete.call_args_list) == {specs[0].name, specs[1].name}
    assert f"[{specs[2].name}] not found, nothing to delete" in caplog.text


def test_deleting_nothing_is_a_success(runner: Runner) -> None:
    assert runner.delete() == 0

    runner.kops_client.delete.assert_not_called()


def test_delete_needs_the_bucket(runner: Runner) -> None:
    runner.bucket.require.side_effect = AWSError("does not exist")

    with pytest.raises(AWSError, match="does not exist"):
        runner.delete()

    runner.kops_client.list_clusters.assert_not_called()
    runner.kops_client.delete.assert_not_called()


def test_a_failing_delete_is_reported(runner: Runner) -> None:
    runner.kops_client.list_clusters.return_value = {spec.name for spec in runner.deployment.cluster_specs()}
    runner.kops_client.delete.side_effect = KOpsError("AccessDenied")

    assert runner.delete() == 1


KOPS_FAILURE = "wait time exceeded during resources deletion"


def _delete_that_fails(runner: Runner) -> ClusterSpec:
    """Make kOps fail to delete the first cluster, and return it."""
    spec = runner.deployment.cluster_specs()[0]
    runner.kops_client.list_clusters.return_value = {spec.name}
    runner.kops_client.delete.side_effect = KOpsError(KOPS_FAILURE)
    return spec


def test_a_failed_delete_says_how_to_remove_the_guardduty_resources_in_the_way(runner: Runner) -> None:
    spec = _delete_that_fails(runner)
    runner.account.guardduty_resources.return_value = [
        GuardDutyResources(vpc_id="vpc-1", endpoints=("vpce-1",), security_groups=("sg-1",))
    ]

    with pytest.raises(KOpsError) as raised:
        runner._delete(spec)

    assert str(raised.value).startswith(KOPS_FAILURE)
    assert "delete-vpc-endpoints --vpc-endpoint-ids vpce-1" in str(raised.value)
    runner.account.guardduty_resources.assert_called_once_with(spec.short_name)


def test_a_failed_delete_without_guardduty_resources_keeps_the_original_error(runner: Runner) -> None:
    spec = _delete_that_fails(runner)
    runner.account.guardduty_resources.return_value = []

    with pytest.raises(KOpsError) as raised:
        runner._delete(spec)

    assert str(raised.value) == KOPS_FAILURE


def test_a_failing_lookup_does_not_hide_the_delete_error(runner: Runner) -> None:
    spec = _delete_that_fails(runner)
    runner.account.guardduty_resources.side_effect = AWSError("UnauthorizedOperation")

    with pytest.raises(KOpsError) as raised:
        runner._delete(spec)

    assert str(raised.value) == KOPS_FAILURE


def test_the_guardduty_advice_reaches_the_failure_report(runner: Runner, caplog: pytest.LogCaptureFixture) -> None:
    _delete_that_fails(runner)
    runner.account.guardduty_resources.return_value = [
        GuardDutyResources(vpc_id="vpc-1", endpoints=(), security_groups=("sg-1",))
    ]

    assert runner.delete() == 1

    assert "delete-security-group --group-id sg-1" in caplog.text


def test_a_delete_that_works_looks_for_nothing(runner: Runner) -> None:
    runner.kops_client.list_clusters.return_value = {runner.deployment.cluster_specs()[0].name}

    assert runner.delete() == 0

    runner.account.guardduty_resources.assert_not_called()


def test_export_covers_every_cluster(runner: Runner) -> None:
    assert runner.export() == 0

    runner.bucket.require.assert_called_once_with()
    assert _names(runner.kops_client.export_kubeconfig.call_args_list) == {
        spec.name for spec in runner.deployment.cluster_specs()
    }


def test_export_needs_the_bucket(runner: Runner) -> None:
    runner.bucket.require.side_effect = AWSError("does not exist")

    with pytest.raises(AWSError, match="does not exist"):
        runner.export()

    runner.kops_client.export_kubeconfig.assert_not_called()


def test_a_failing_export_is_reported(runner: Runner) -> None:
    runner.kops_client.export_kubeconfig.side_effect = KOpsError("no such cluster")

    assert runner.export() == 1
