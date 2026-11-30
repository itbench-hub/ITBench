"""Checking that the account has room for the clusters before anything is created."""

import logging

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from itbench_kops import aws
from itbench_kops.deployment import ClusterSpec
from itbench_kops.errors import AWSError

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AWSResource:
    """A resource with an AWS quota."""

    name: str
    quota_code: str
    service_code: str


VCPUS = AWSResource("Running On-Demand Standard vCPUs", "L-1216C47A", "ec2")
VPCS = AWSResource("VPCs", "L-F678F1CE", "vpc")
INTERNET_GATEWAYS = AWSResource("Internet gateways", "L-A4707A72", "vpc")
NETWORK_LOAD_BALANCERS = AWSResource("Network Load Balancers", "L-69A177A2", "elasticloadbalancing")


@dataclass(frozen=True, slots=True)
class AWSRequirement:
    """What the new clusters need of one resource, against what the account has."""

    needed: int
    quota: int
    resource: AWSResource
    used: int

    @property
    def available(self) -> int:
        return max(self.quota - self.used, 0)

    @property
    def is_short(self) -> bool:
        return self.needed > self.available

    def describe(self) -> str:
        return (
            f"{self.resource.name}: needs {self.needed}, {self.available} available "
            f"(quota {self.quota}, {self.used} in use)"
        )


def vcpus_needed(specs: Sequence[ClusterSpec], vcpus: Mapping[str, int]) -> int:
    """The vCPUs of the clusters. Of the fallbacks of an instance type the largest counts, to be safe."""
    return sum(
        aws.CONTROL_PLANES * _largest(spec.control_plane_instance_types, vcpus)
        + spec.workers * _largest(spec.worker_instance_types, vcpus)
        for spec in specs
    )


def _largest(instance_types: Sequence[str], vcpus: Mapping[str, int]) -> int:
    known = [vcpus[instance_type] for instance_type in instance_types if instance_type in vcpus]
    if not known:
        raise AWSError(f"None of the instance types {', '.join(instance_types)} exist in this region.")
    return max(known)


def shortfall_message(short: Sequence[AWSRequirement], clusters: int) -> str:
    lines = [f"The account does not have room for {clusters} new cluster(s). Nothing was created."]
    lines.extend(f"  - {requirement.describe()}" for requirement in short)
    lines.append("Ask an AWS administrator to raise these quotas, or delete resources you do not need.")
    lines.append("This check cannot see InsufficientInstanceCapacity, or other people using the same room at once.")
    return "\n".join(lines)


class QuotaCheck:
    """Whether the quotas of an account have room for some new clusters."""

    def __init__(self, account: aws.AWS) -> None:
        self._account = account

    def requirements(self, specs: Sequence[ClusterSpec]) -> list[AWSRequirement]:
        """What the clusters need, the quotas that apply and what is in use, all read from the account."""
        instance_types = sorted(
            {name for spec in specs for name in (*spec.control_plane_instance_types, *spec.worker_instance_types)}
        )
        vcpus = self._account.vcpus_by_instance_type(instance_types)
        demands = (
            (VCPUS, vcpus_needed(specs, vcpus), self._account.standard_vcpus_in_use()),
            (VPCS, len(specs), self._account.vpcs_in_use()),
            (INTERNET_GATEWAYS, len(specs), self._account.internet_gateways_in_use()),
            (NETWORK_LOAD_BALANCERS, len(specs), self._account.network_load_balancers_in_use()),
        )
        return [
            AWSRequirement(
                needed=needed,
                quota=self._account.service_quota(resource.service_code, resource.quota_code),
                resource=resource,
                used=used,
            )
            for resource, needed, used in demands
        ]

    def preflight(self, specs: Sequence[ClusterSpec]) -> None:
        """Raise AWSError when the clusters, which must not exist yet, would not fit in the account's quotas."""
        if not specs:
            return
        requirements = self.requirements(specs)
        for requirement in requirements:
            LOGGER.info("Quota check: %s", requirement.describe())
        if short := [requirement for requirement in requirements if requirement.is_short]:
            raise AWSError(shortfall_message(short, len(specs)))
