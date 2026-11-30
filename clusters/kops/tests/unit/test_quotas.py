"""Tests for the quota preflight. The AWS account is a stand-in: nothing here reads a real one."""

import logging

from unittest.mock import create_autospec

import pytest

from itbench_kops import quotas
from itbench_kops.aws import AWS
from itbench_kops.deployment import Deployment
from itbench_kops.errors import AWSError
from itbench_kops.quotas import AWSRequirement, QuotaCheck

VCPUS = {
    "m6i.2xlarge": 8,
    "m6i.large": 2,
    "m6i.xlarge": 4,
    "m7i.2xlarge": 8,
    "m7i.large": 2,
    "m7i.xlarge": 4,
    "m8i.2xlarge": 8,
    "m8i.large": 2,
    "m8i.xlarge": 4,
    "t3.large": 2,
    "t3a.large": 2,
}
QUOTAS = {"L-1216C47A": 3460, "L-69A177A2": 300, "L-A4707A72": 25, "L-F678F1CE": 25}

# The orchestrator has 2 + 2 * 2 vCPUs and each of the three environments 4 + 3 * 8.
STACK_VCPUS = 6 + 3 * 28


def account(
    *, vcpus_in_use: int = 0, vpcs: int = 0, gateways: int = 0, balancers: int = 0, quota: dict[str, int] | None = None
) -> AWS:
    """An account with these quotas and this much in use."""
    quota_by_code = {**QUOTAS, **(quota or {})}
    stand_in = create_autospec(AWS, instance=True)
    stand_in.vcpus_by_instance_type.return_value = VCPUS
    stand_in.service_quota.side_effect = lambda service_code, quota_code: quota_by_code[quota_code]
    stand_in.standard_vcpus_in_use.return_value = vcpus_in_use
    stand_in.vpcs_in_use.return_value = vpcs
    stand_in.internet_gateways_in_use.return_value = gateways
    stand_in.network_load_balancers_in_use.return_value = balancers
    return stand_in


def test_the_vcpus_of_a_stack_add_up(deployment: Deployment) -> None:
    assert quotas.vcpus_needed(deployment.cluster_specs(), VCPUS) == STACK_VCPUS


def test_the_largest_fallback_is_the_one_that_counts(deployment: Deployment) -> None:
    environment = deployment.cluster_specs()[1]

    assert quotas.vcpus_needed([environment], {**VCPUS, "m6i.2xlarge": 16}) == 4 + 3 * 16


def test_an_instance_type_the_region_lacks_is_skipped(deployment: Deployment) -> None:
    available = {name: count for name, count in VCPUS.items() if not name.startswith("m8i")}

    assert quotas.vcpus_needed(deployment.cluster_specs(), available) == STACK_VCPUS


def test_no_instance_type_in_the_region_is_an_error(deployment: Deployment) -> None:
    with pytest.raises(AWSError, match=r"None of the instance types m8i\.large, m7i\.large, m6i\.large"):
        quotas.vcpus_needed(deployment.cluster_specs(), {})


def test_what_is_available_is_never_negative() -> None:
    requirement = AWSRequirement(needed=1, quota=5, resource=quotas.VPCS, used=9)

    assert requirement.available == 0
    assert requirement.is_short


def test_a_requirement_that_fits_exactly_is_not_short() -> None:
    assert not AWSRequirement(needed=5, quota=25, resource=quotas.VPCS, used=20).is_short


def test_a_requirement_describes_itself() -> None:
    requirement = AWSRequirement(needed=5, quota=25, resource=quotas.VPCS, used=22)

    assert requirement.describe() == "VPCs: needs 5, 3 available (quota 25, 22 in use)"


def test_the_instance_types_of_every_cluster_are_looked_up_once(deployment: Deployment) -> None:
    stand_in = account()

    QuotaCheck(stand_in).requirements(deployment.cluster_specs())

    stand_in.vcpus_by_instance_type.assert_called_once_with(sorted(VCPUS))


def test_the_preflight_passes_when_the_account_has_room(
    deployment: Deployment, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        QuotaCheck(account(vpcs=3)).preflight(deployment.cluster_specs())

    assert f"Running On-Demand Standard vCPUs: needs {STACK_VCPUS}, 3460 available" in caplog.text
    assert "VPCs: needs 4, 22 available (quota 25, 3 in use)" in caplog.text


def test_the_preflight_names_every_shortfall_and_nothing_else(deployment: Deployment) -> None:
    with pytest.raises(AWSError) as error:
        QuotaCheck(account(vpcs=22, balancers=298)).preflight(deployment.cluster_specs())

    message = str(error.value)
    assert "room for 4 new cluster(s). Nothing was created." in message
    assert "VPCs: needs 4, 3 available (quota 25, 22 in use)" in message
    assert "Network Load Balancers: needs 4, 2 available (quota 300, 298 in use)" in message
    assert "Internet gateways" not in message
    assert "Running On-Demand" not in message
    assert "administrator" in message


def test_vcpus_that_are_already_in_use_are_not_available(deployment: Deployment) -> None:
    specs = deployment.cluster_specs()

    QuotaCheck(account(vcpus_in_use=3460 - STACK_VCPUS)).preflight(specs)

    with pytest.raises(AWSError, match="Standard vCPUs"):
        QuotaCheck(account(vcpus_in_use=3460 - STACK_VCPUS + 1)).preflight(specs)


def test_a_low_quota_is_a_shortfall(deployment: Deployment) -> None:
    with pytest.raises(AWSError, match="Internet gateways: needs 4, 3 available"):
        QuotaCheck(account(quota={"L-A4707A72": 3})).preflight(deployment.cluster_specs())


def test_no_new_clusters_means_nothing_is_checked() -> None:
    stand_in = account()

    QuotaCheck(stand_in).preflight([])

    stand_in.vcpus_by_instance_type.assert_not_called()
    stand_in.service_quota.assert_not_called()
