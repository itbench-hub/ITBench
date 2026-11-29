"""Everything that is specific to AWS: names, cluster sizes, the S3 state bucket, availability zones and quotas.

This is the only module that imports boto3.
"""

import logging
import re
import threading

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import boto3

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError, PartialCredentialsError, SSOError

from itbench_kops.errors import AWSError

LOGGER = logging.getLogger(__name__)

CLUSTER_NAME_SUFFIX = "aws.k8s.local"
DEFAULT_BUCKET_REGION = "us-east-1"
STATE_STORE_PREFIX = "s3://"

# Cluster sizes. Each role lists instance types in order of preference: kOps turns the list into a mixed instance
# policy. The types in a list have the same vCPU and memory, so a fallback changes the generation, not the size.
ENVIRONMENT_CONTROL_PLANE_INSTANCE_TYPES = ("m8i.xlarge", "m7i.xlarge", "m6i.xlarge")
ENVIRONMENT_WORKER_INSTANCE_TYPES = ("m8i.2xlarge", "m7i.2xlarge", "m6i.2xlarge")
ENVIRONMENT_WORKERS = 3
ORCHESTRATOR_CONTROL_PLANE_INSTANCE_TYPES = ("m8i.large", "m7i.large", "m6i.large")
ORCHESTRATOR_WORKER_INSTANCE_TYPES = ("t3a.large", "t3.large")
ORCHESTRATOR_WORKERS = 2

CONTROL_PLANES = 1

# The instance families the Running On-Demand Standard quota counts (A, C, D, H, I, M, R, T, Z, and their variants
# such as im4gn). Other families, such as inf, hpc, mac and trn, have quotas of their own.
_STANDARD_FAMILY = re.compile(r"^(?:[acdhmrtz]|im|is|i)\d")

# AWS tag values allow more, but kOps takes labels as comma separated key=value pairs, so keep to a safe subset.
_UNSAFE_TAG_CHARACTERS = re.compile(r"[^A-Za-z0-9_.:/+@-]")
_MAX_TAG_VALUE_LENGTH = 256

_CONFIG = Config(connect_timeout=10, read_timeout=60)


def tag_value(value: str) -> str:
    """A value that is safe in a tag and in kOps' comma separated cloud labels."""
    return _UNSAFE_TAG_CHARACTERS.sub("_", value)[:_MAX_TAG_VALUE_LENGTH]


def configured_region() -> str | None:
    """The region boto3 and the AWS CLI would use: AWS_DEFAULT_REGION or `~/.aws/config`. None if neither is set."""
    return boto3.Session().region_name


def http_status(error: ClientError) -> int:
    """The HTTP status of a failed API call. A HEAD request has no body, so this is all `head_bucket` reports."""
    return int(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))


@contextmanager
def translate_errors() -> Iterator[None]:
    """Turn the errors boto3 can raise into AWSError, with advice for the ones people can fix."""
    try:
        yield
    except (NoCredentialsError, PartialCredentialsError) as error:
        raise AWSError("AWS credentials were not found. Run: mise -E kops run configure:aws") from error
    except SSOError as error:
        raise AWSError(f"The AWS SSO session is missing or expired. Run: aws sso login ({error})") from error
    except ClientError as error:
        details = error.response.get("Error", {})
        raise AWSError(f"AWS {error.operation_name} failed: {details.get('Code')}: {details.get('Message')}") from error
    except BotoCoreError as error:
        raise AWSError(f"AWS request failed: {error}") from error


@dataclass(frozen=True, slots=True)
class GuardDutyResources:
    """What GuardDuty Runtime Monitoring created in one VPC. kOps does not own it, so `kops delete` cannot remove it."""

    vpc_id: str
    endpoints: tuple[str, ...]
    security_groups: tuple[str, ...]

    def cleanup_text(self) -> str:
        """What to run to remove them. Nothing is run for the user: the account may not be theirs to change.

        Every command is on a line of its own and short enough not to be wrapped by the terminal, so it can be copied
        whole. The security group cannot be deleted while the endpoint's network interface exists, so the user is told
        to retry that command instead of being given a long one to check for the interface.
        """
        command = "mise -E kops exec -- aws"
        lines = [
            f"GuardDuty created resources in {self.vpc_id} that kOps does not own, so the VPC cannot be deleted.",
            "Remove them, then run the delete again. Repeating it is safe.",
        ]
        if self.endpoints:
            lines += [
                "Delete the endpoint:",
                f"    {command} ec2 delete-vpc-endpoints --vpc-endpoint-ids {' '.join(self.endpoints)}",
            ]
        if self.security_groups:
            lines.append(
                "Delete the security group. Until the endpoint is gone this fails, so retry it after about two minutes:"
            )
            lines += [f"    {command} ec2 delete-security-group --group-id {group}" for group in self.security_groups]
        return "\n".join(lines)


class AWS:
    """One AWS account and region, reached through a single boto3 session.

    Every service client is created once and shared. boto3 clients are thread safe, but creating them from a
    session is not, so the clients are created under a lock.
    """

    def __init__(self, region: str, session: boto3.Session | None = None) -> None:
        self.region = region
        self._clients: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._session = session or boto3.Session()

    def client(self, service: str) -> Any:
        """The client of a service. boto3 clients are untyped."""
        with self._lock:
            if service not in self._clients:
                self._clients[service] = self._session.client(service, region_name=self.region, config=_CONFIG)
            return self._clients[service]

    def caller_arn(self) -> str:
        """The ARN of the identity the credentials belong to. For SSO and assumed roles it contains the session name."""
        with translate_errors():
            return self.client("sts").get_caller_identity()["Arn"]

    def resolve_zone(self, zone: str | None) -> str:
        """The given zone, or the first available zone of the region."""
        if zone:
            return zone
        with translate_errors():
            response = self.client("ec2").describe_availability_zones(
                Filters=[
                    {"Name": "state", "Values": ["available"]},
                    {"Name": "zone-type", "Values": ["availability-zone"]},
                ]
            )
        zones = sorted(item["ZoneName"] for item in response["AvailabilityZones"])
        if not zones:
            raise AWSError(f"No available availability zones found in region '{self.region}'.")
        return zones[0]

    def vcpus_by_instance_type(self, instance_types: list[str]) -> dict[str, int]:
        """The vCPU count of each instance type that exists in the region. Types the region lacks are left out."""
        filters = [{"Name": "instance-type", "Values": instance_types}]
        items = self._paginate("ec2", "describe_instance_types", "InstanceTypes", Filters=filters)
        return {item["InstanceType"]: item["VCpuInfo"]["DefaultVCpus"] for item in items}

    def service_quota(self, service_code: str, quota_code: str) -> int:
        """The quota that applies to the account. Some quotas have no applied value, so the default is used then."""
        with translate_errors():
            quotas = self.client("service-quotas")
            try:
                response = quotas.get_service_quota(ServiceCode=service_code, QuotaCode=quota_code)
            except quotas.exceptions.NoSuchResourceException:
                response = quotas.get_aws_default_service_quota(ServiceCode=service_code, QuotaCode=quota_code)
        return int(response["Quota"]["Value"])

    def standard_vcpus_in_use(self) -> int:
        """The vCPUs of the pending and running On-Demand instances in the Standard families."""
        filters = [{"Name": "instance-state-name", "Values": ["pending", "running"]}]
        reservations = self._paginate("ec2", "describe_instances", "Reservations", Filters=filters)
        return sum(
            instance["CpuOptions"]["CoreCount"] * instance["CpuOptions"]["ThreadsPerCore"]
            for reservation in reservations
            for instance in reservation["Instances"]
            if _STANDARD_FAMILY.match(instance["InstanceType"]) and instance.get("InstanceLifecycle") != "spot"
        )

    def guardduty_resources(self, short_name: str) -> list[GuardDutyResources]:
        """What GuardDuty left in the VPCs of a cluster, which is found by its `itbench:name` tag.

        Only resources tagged `GuardDutyManaged=true` inside those VPCs count. A VPC without any is left out.
        """
        vpcs = self._paginate(
            "ec2", "describe_vpcs", "Vpcs", Filters=[{"Name": "tag:itbench:name", "Values": [tag_value(short_name)]}]
        )
        found = []
        for vpc in vpcs:
            filters = [
                {"Name": "vpc-id", "Values": [vpc["VpcId"]]},
                {"Name": "tag:GuardDutyManaged", "Values": ["true"]},
            ]
            endpoints = self._paginate("ec2", "describe_vpc_endpoints", "VpcEndpoints", Filters=filters)
            groups = self._paginate("ec2", "describe_security_groups", "SecurityGroups", Filters=filters)
            if endpoints or groups:
                found.append(
                    GuardDutyResources(
                        vpc_id=vpc["VpcId"],
                        endpoints=tuple(endpoint["VpcEndpointId"] for endpoint in endpoints),
                        security_groups=tuple(group["GroupId"] for group in groups),
                    )
                )
        return found

    def vpcs_in_use(self) -> int:
        return len(self._paginate("ec2", "describe_vpcs", "Vpcs"))

    def internet_gateways_in_use(self) -> int:
        return len(self._paginate("ec2", "describe_internet_gateways", "InternetGateways"))

    def network_load_balancers_in_use(self) -> int:
        balancers = self._paginate("elbv2", "describe_load_balancers", "LoadBalancers")
        return sum(balancer["Type"] == "network" for balancer in balancers)

    def _paginate(self, service: str, operation: str, key: str, **arguments: Any) -> list[dict[str, Any]]:
        """Every item of a paginated call."""
        with translate_errors():
            paginator = self.client(service).get_paginator(operation)
            return [item for page in paginator.paginate(**arguments) for item in page[key]]


class S3Bucket:
    """The S3 bucket that holds the kOps state."""

    def __init__(self, account: AWS, name: str) -> None:
        self.name = name
        self._aws = account

    def exists(self) -> bool:
        """Whether the bucket exists and is reachable. A 403 is not "missing": it is an access problem."""
        with translate_errors():
            try:
                self._aws.client("s3").head_bucket(Bucket=self.name)
            except ClientError as error:
                match http_status(error):
                    case 404:
                        return False
                    case 403:
                        raise AWSError(
                            f"Access to S3 bucket '{self.name}' was denied (403). The bucket may belong to another "
                            "account, your credentials may lack permission, or the bucket may be in a different region."
                        ) from error
                    case _:
                        raise
        return True

    def create(self) -> None:
        """Create the bucket unless it exists. A bucket that already belongs to this account counts as success."""
        if self.exists():
            return
        arguments: dict[str, Any] = {"Bucket": self.name}
        if self._aws.region != DEFAULT_BUCKET_REGION:
            arguments["CreateBucketConfiguration"] = {"LocationConstraint": self._aws.region}
        with translate_errors():
            s3 = self._aws.client("s3")
            try:
                s3.create_bucket(**arguments)
            except s3.exceptions.BucketAlreadyOwnedByYou:
                return
        LOGGER.info("Created S3 state bucket '%s' in %s.", self.name, self._aws.region)

    def require(self) -> None:
        """Raise unless the bucket exists. For commands that act on clusters that a create made earlier."""
        if not self.exists():
            raise AWSError(f"S3 state bucket '{self.name}' does not exist. Create a cluster first.")
