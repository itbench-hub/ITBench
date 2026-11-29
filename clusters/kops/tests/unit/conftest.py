"""Shared fixtures for the itbench-kops unit tests. Nothing here calls AWS or kops."""

import pytest

from itbench_kops import aws
from itbench_kops.deployment import Deployment

# mise sets these for real runs. They must not leak into tests that rely on the defaults.
_AMBIENT_VARIABLES = (
    "AWS_DEFAULT_REGION",
    "AWS_REGION",
    "ITBENCH_CLUSTER_BUCKET",
    "ITBENCH_CLUSTER_ENVIRONMENTS",
    "ITBENCH_CLUSTER_KUBERNETES_VERSION",
    "ITBENCH_CLUSTER_NAME_PREFIX",
    "ITBENCH_CLUSTER_PARALLELISM",
    "ITBENCH_CLUSTER_ZONE",
    "KOPS_STATE_STORE",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _AMBIENT_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    # The region in the developer's ~/.aws/config must not decide the result.
    monkeypatch.setattr(aws, "configured_region", lambda: "us-east-1")


@pytest.fixture
def deployment() -> Deployment:
    """The clusters of a stack: an orchestrator and three environments."""
    return Deployment(
        bucket="itbench-dev",
        environments=3,
        kubernetes_version=None,
        name_prefix="itbench-dev-stack",
        orchestrator=True,
        parallelism=5,
        region="us-east-1",
        zone=None,
    )
