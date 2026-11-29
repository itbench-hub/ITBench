"""Tests for the AWS module. botocore's Stubber answers the API calls: nothing reaches AWS."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest.mock import MagicMock

import boto3
import pytest

from botocore.exceptions import NoCredentialsError, SSOError
from botocore.stub import Stubber

from itbench_kops import aws
from itbench_kops.aws import AWS, S3Bucket
from itbench_kops.errors import AWSError


@contextmanager
def stubbed(service: str, region: str = "us-east-1") -> Iterator[tuple[AWS, Stubber]]:
    """An account whose client for the service answers from a stubber instead of AWS."""
    session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
    account = AWS(region, session)
    with Stubber(account.client(service)) as stubber:
        yield account, stubber
        stubber.assert_no_pending_responses()


def test_an_existing_bucket_needs_nothing_else() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_response("head_bucket", {}, {"Bucket": "b"})

        S3Bucket(account, "b").create()


def test_a_missing_bucket_is_created() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="404", http_status_code=404)
        s3.add_response("create_bucket", {}, {"Bucket": "b"})

        S3Bucket(account, "b").create()


def test_a_bucket_outside_us_east_1_gets_a_location_constraint() -> None:
    with stubbed("s3", "eu-west-1") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="404", http_status_code=404)
        s3.add_response(
            "create_bucket",
            {},
            {"Bucket": "b", "CreateBucketConfiguration": {"LocationConstraint": "eu-west-1"}},
        )

        S3Bucket(account, "b").create()


def test_a_bucket_that_exists_is_reported_as_existing() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_response("head_bucket", {}, {"Bucket": "b"})

        assert S3Bucket(account, "b").exists() is True


def test_a_missing_bucket_is_reported_as_missing() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="404", http_status_code=404)

        assert S3Bucket(account, "b").exists() is False


def test_requiring_a_missing_bucket_is_an_error() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="404", http_status_code=404)

        with pytest.raises(AWSError, match="does not exist"):
            S3Bucket(account, "b").require()


def test_requiring_an_existing_bucket_is_fine() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_response("head_bucket", {}, {"Bucket": "b"})

        S3Bucket(account, "b").require()


@pytest.mark.parametrize("operation", ["create", "exists", "require"])
def test_a_forbidden_bucket_is_not_treated_as_missing(operation: str) -> None:
    with stubbed("s3") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="403", http_status_code=403)

        with pytest.raises(AWSError, match=r"denied \(403\).*another account.*different region"):
            getattr(S3Bucket(account, "b"), operation)()


def test_other_access_errors_are_reported_with_their_code() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="500", http_status_code=500)

        with pytest.raises(AWSError, match="HeadBucket failed: 500"):
            S3Bucket(account, "b").create()


def test_a_bucket_already_owned_by_you_counts_as_success() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="404", http_status_code=404)
        s3.add_client_error("create_bucket", service_error_code="BucketAlreadyOwnedByYou", http_status_code=409)

        S3Bucket(account, "b").create()


def test_other_create_errors_fail() -> None:
    with stubbed("s3") as (account, s3):
        s3.add_client_error("head_bucket", service_error_code="404", http_status_code=404)
        s3.add_client_error("create_bucket", service_error_code="BucketAlreadyExists", http_status_code=409)

        with pytest.raises(AWSError, match="CreateBucket failed: BucketAlreadyExists"):
            S3Bucket(account, "b").create()


def test_missing_credentials_point_at_the_configure_task() -> None:
    with pytest.raises(AWSError, match="configure:aws"), aws.translate_errors():
        raise NoCredentialsError


def test_an_expired_sso_session_points_at_the_login_command() -> None:
    with pytest.raises(AWSError, match="aws sso login"), aws.translate_errors():
        raise SSOError


def _session() -> MagicMock:
    """A session that makes a new client for every call, so sharing can be told from repeating."""
    session = MagicMock()
    session.client.side_effect = lambda service, **_: MagicMock(name=service)
    return session


def test_a_client_is_created_once_per_service() -> None:
    session = _session()
    account = AWS("us-east-1", session)

    assert account.client("ec2") is account.client("ec2")
    assert account.client("s3") is not account.client("ec2")
    assert [call.args[0] for call in session.client.call_args_list] == ["ec2", "s3"]


def test_threads_share_one_client_per_service() -> None:
    session = _session()
    account = AWS("us-east-1", session)

    with ThreadPoolExecutor(max_workers=8) as pool:
        clients = list(pool.map(lambda _: account.client("ec2"), range(64)))

    assert all(client is clients[0] for client in clients)
    session.client.assert_called_once()


def test_clients_are_made_for_the_region_of_the_account() -> None:
    session = MagicMock()

    AWS("eu-west-1", session).client("ec2")

    assert session.client.call_args.kwargs["region_name"] == "eu-west-1"


def test_an_explicit_zone_skips_the_query() -> None:
    session = MagicMock()

    assert AWS("us-east-1", session).resolve_zone("us-east-1d") == "us-east-1d"

    session.client.assert_not_called()


def test_the_first_available_zone_is_used_by_default() -> None:
    zones = {"AvailabilityZones": [{"ZoneName": "us-east-1c"}, {"ZoneName": "us-east-1a"}, {"ZoneName": "us-east-1b"}]}
    expected = {
        "Filters": [
            {"Name": "state", "Values": ["available"]},
            {"Name": "zone-type", "Values": ["availability-zone"]},
        ]
    }
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_availability_zones", zones, expected)

        assert account.resolve_zone(None) == "us-east-1a"


def test_a_region_without_zones_is_an_error() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_availability_zones", {"AvailabilityZones": []})

        with pytest.raises(AWSError, match="No available availability zones"):
            account.resolve_zone(None)


def test_a_failing_zone_query_is_an_error_not_a_guess() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_client_error("describe_availability_zones", service_error_code="UnauthorizedOperation")

        with pytest.raises(AWSError, match="UnauthorizedOperation"):
            account.resolve_zone(None)


def test_the_caller_arn_comes_from_sts() -> None:
    arn = "arn:aws:sts::123456789012:assumed-role/Dev/you@example.com"
    identity = {"UserId": "AROA:you@example.com", "Account": "123456789012", "Arn": arn}
    with stubbed("sts") as (account, sts):
        sts.add_response("get_caller_identity", identity)

        assert account.caller_arn() == arn


def test_a_failing_identity_lookup_is_an_error() -> None:
    with stubbed("sts") as (account, sts):
        sts.add_client_error("get_caller_identity", service_error_code="ExpiredToken")

        with pytest.raises(AWSError, match="ExpiredToken"):
            account.caller_arn()


@pytest.mark.parametrize(
    "value",
    [
        "itbench-dev-environment-1",
        "arn:aws:sts::123456789012:assumed-role/Dev/you@example.com",
    ],
)
def test_safe_tag_values_are_left_alone(value: str) -> None:
    assert aws.tag_value(value) == value


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a,b=c d", "a_b_c_d"),
        ("Jane O'Neil <jane@example.com>", "Jane_O_Neil__jane@example.com_"),
    ],
)
def test_tag_values_never_contain_commas_or_spaces(value: str, expected: str) -> None:
    assert aws.tag_value(value) == expected


def test_tag_values_are_cut_to_the_aws_limit() -> None:
    assert len(aws.tag_value("a" * 1000)) == 256


def test_the_vcpus_of_each_instance_type_are_read_from_ec2() -> None:
    response = {
        "InstanceTypes": [
            {"InstanceType": "m7i.large", "VCpuInfo": {"DefaultVCpus": 2}},
            {"InstanceType": "m7i.xlarge", "VCpuInfo": {"DefaultVCpus": 4}},
        ]
    }
    expected = {"Filters": [{"Name": "instance-type", "Values": ["m7i.large", "m7i.xlarge", "m9i.large"]}]}
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_instance_types", response, expected)

        vcpus = account.vcpus_by_instance_type(["m7i.large", "m7i.xlarge", "m9i.large"])

    assert vcpus == {"m7i.large": 2, "m7i.xlarge": 4}


def test_the_applied_quota_is_used_when_there_is_one() -> None:
    arguments = {"ServiceCode": "vpc", "QuotaCode": "L-F678F1CE"}
    with stubbed("service-quotas") as (account, quotas):
        quotas.add_response("get_service_quota", {"Quota": {"Value": 50.0}}, arguments)

        assert account.service_quota("vpc", "L-F678F1CE") == 50


def test_the_default_quota_is_used_when_none_is_applied() -> None:
    arguments = {"ServiceCode": "vpc", "QuotaCode": "L-F678F1CE"}
    with stubbed("service-quotas") as (account, quotas):
        quotas.add_client_error("get_service_quota", service_error_code="NoSuchResourceException", http_status_code=404)
        quotas.add_response("get_aws_default_service_quota", {"Quota": {"Value": 25.0}}, arguments)

        assert account.service_quota("vpc", "L-F678F1CE") == 25


def test_a_failing_quota_lookup_is_an_error() -> None:
    with stubbed("service-quotas") as (account, quotas):
        quotas.add_client_error("get_service_quota", service_error_code="AccessDeniedException", http_status_code=403)

        with pytest.raises(AWSError, match="AccessDeniedException"):
            account.service_quota("vpc", "L-F678F1CE")


def _instance(instance_type: str, cores: int, threads: int, **extra: str) -> dict[str, object]:
    return {"InstanceType": instance_type, "CpuOptions": {"CoreCount": cores, "ThreadsPerCore": threads}, **extra}


def test_only_on_demand_standard_instances_count_as_vcpus_in_use() -> None:
    reservations = {
        "Reservations": [
            {"Instances": [_instance("m7i.xlarge", 2, 2), _instance("t3.large", 1, 2)]},
            {
                "Instances": [
                    _instance("m7i.large", 1, 2, InstanceLifecycle="spot"),
                    _instance("inf2.xlarge", 2, 2),
                    _instance("p4d.24xlarge", 48, 2),
                    _instance("mac2.metal", 8, 1),
                ]
            },
        ]
    }
    expected = {"Filters": [{"Name": "instance-state-name", "Values": ["pending", "running"]}]}
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_instances", reservations, expected)

        assert account.standard_vcpus_in_use() == 4 + 2


def test_every_page_of_a_listing_is_counted() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_vpcs", {"Vpcs": [{}, {}], "NextToken": "next"})
        ec2.add_response("describe_vpcs", {"Vpcs": [{}]}, {"NextToken": "next"})

        assert account.vpcs_in_use() == 3


def test_internet_gateways_are_counted() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_internet_gateways", {"InternetGateways": [{}, {}]})

        assert account.internet_gateways_in_use() == 2


def test_only_network_load_balancers_are_counted() -> None:
    types = ["network", "application", "network", "gateway"]
    balancers = {"LoadBalancers": [{"Type": balancer_type} for balancer_type in types]}
    with stubbed("elbv2") as (account, elbv2):
        elbv2.add_response("describe_load_balancers", balancers)

        assert account.network_load_balancers_in_use() == 2


def test_a_failing_listing_is_an_error() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_client_error("describe_vpcs", service_error_code="UnauthorizedOperation")

        with pytest.raises(AWSError, match="UnauthorizedOperation"):
            account.vpcs_in_use()


def _guardduty_filters(vpc_id: str) -> dict:
    return {"Filters": [{"Name": "vpc-id", "Values": [vpc_id]}, {"Name": "tag:GuardDutyManaged", "Values": ["true"]}]}


def test_guardduty_resources_are_those_tagged_in_the_vpcs_of_the_cluster() -> None:
    by_name = {"Filters": [{"Name": "tag:itbench:name", "Values": ["itbench-dev-environment-1"]}]}
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_vpcs", {"Vpcs": [{"VpcId": "vpc-1"}]}, by_name)
        ec2.add_response(
            "describe_vpc_endpoints", {"VpcEndpoints": [{"VpcEndpointId": "vpce-1"}]}, _guardduty_filters("vpc-1")
        )
        ec2.add_response(
            "describe_security_groups", {"SecurityGroups": [{"GroupId": "sg-1"}]}, _guardduty_filters("vpc-1")
        )

        found = account.guardduty_resources("itbench-dev-environment-1")

    assert found == [aws.GuardDutyResources(vpc_id="vpc-1", endpoints=("vpce-1",), security_groups=("sg-1",))]


def test_a_vpc_without_guardduty_resources_is_left_out() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_vpcs", {"Vpcs": [{"VpcId": "vpc-1"}]})
        ec2.add_response("describe_vpc_endpoints", {"VpcEndpoints": []})
        ec2.add_response("describe_security_groups", {"SecurityGroups": []})

        assert account.guardduty_resources("itbench-dev-environment-1") == []


def test_a_cluster_without_vpcs_has_no_guardduty_resources() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_response("describe_vpcs", {"Vpcs": []})

        assert account.guardduty_resources("itbench-dev-environment-1") == []


def test_a_failing_guardduty_lookup_is_an_aws_error() -> None:
    with stubbed("ec2") as (account, ec2):
        ec2.add_client_error("describe_vpcs", service_error_code="UnauthorizedOperation")

        with pytest.raises(AWSError, match="UnauthorizedOperation"):
            account.guardduty_resources("itbench-dev-environment-1")


def test_the_cleanup_text_deletes_the_endpoint_before_the_security_group() -> None:
    resources = aws.GuardDutyResources(vpc_id="vpc-1", endpoints=("vpce-1", "vpce-2"), security_groups=("sg-1",))

    text = resources.cleanup_text()

    assert "vpc-1" in text
    assert "delete-vpc-endpoints --vpc-endpoint-ids vpce-1 vpce-2" in text
    assert "Repeating it is safe" in text
    assert "retry it" in text
    assert text.index("delete-vpc-endpoints") < text.index("delete-security-group --group-id sg-1")


def test_the_cleanup_text_has_no_endpoint_steps_without_endpoints() -> None:
    resources = aws.GuardDutyResources(vpc_id="vpc-1", endpoints=(), security_groups=("sg-1",))

    text = resources.cleanup_text()

    assert "delete-vpc-endpoints" not in text
    assert "delete-security-group --group-id sg-1" in text


def test_every_command_in_the_cleanup_text_is_on_a_line_of_its_own() -> None:
    resources = aws.GuardDutyResources(vpc_id="vpc-1", endpoints=("vpce-1",), security_groups=("sg-1", "sg-2"))

    commands = [line for line in resources.cleanup_text().splitlines() if line.startswith("    ")]

    assert len(commands) == 3
    assert all(line.strip().startswith("mise -E kops exec -- aws ") for line in commands)
