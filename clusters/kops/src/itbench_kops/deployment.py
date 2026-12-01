"""The clusters of a deployment: which ones exist, how they are named, and the settings read from the environment."""

import re

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Self

from itbench_kops import aws
from itbench_kops.errors import ConfigError

# The S3 naming rules: 3 to 63 lowercase letters, digits, dots and hyphens, starting and ending with a letter or digit.
_BUCKET_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")

DEFAULT_ENVIRONMENTS = 4
DEFAULT_NAME_PREFIX = "itbench-dev"
DEFAULT_PARALLELISM = 5


class ClusterRole(StrEnum):
    """Cluster roles within an ITBench deployment."""

    ENVIRONMENT = "environment"
    ORCHESTRATOR = "orchestrator"


class Target(StrEnum):
    """What a command operates on."""

    ENVIRONMENT_CLUSTER = "environment"
    ORCHESTRATOR_CLUSTER = "orchestrator"
    ENVIRONMENT_ORCHESTRATOR_STACK = "stack"


@dataclass(frozen=True, slots=True)
class ClusterSpec:
    """A single cluster to operate on."""

    control_plane_instance_types: tuple[str, ...]
    name: str
    role: ClusterRole
    worker_instance_types: tuple[str, ...]
    workers: int

    @property
    def short_name(self) -> str:
        """The name without the cloud suffix. The suffix is the same for every cluster, so it is no use as a tag."""
        return self.name.removesuffix(f"-{aws.CLUSTER_NAME_SUFFIX}")

    def cloud_labels(self, owner: str) -> str:
        """The tags kOps puts on the cluster's AWS resources, as `--cloud-labels` takes them."""
        return f"itbench:owner={aws.tag_value(owner)},itbench:name={aws.tag_value(self.short_name)}"


@dataclass(frozen=True, slots=True)
class Deployment:
    """The fleet of clusters one command operates on, and the S3 bucket their kOps state lives in."""

    bucket: str
    environments: int
    kubernetes_version: str | None
    name_prefix: str
    orchestrator: bool
    parallelism: int
    region: str
    zone: str | None

    def __post_init__(self) -> None:
        if not _BUCKET_NAME.fullmatch(self.bucket):
            raise ConfigError(
                f"ITBENCH_CLUSTER_BUCKET must be an S3 bucket name, not a URL: 3 to 63 lowercase letters, digits, "
                f"dots and hyphens. Got '{self.bucket}'."
            )

    @classmethod
    def from_environment(cls, target: Target, environ: Mapping[str, str]) -> Self:
        """Build the deployment for a target from environment variables. mise sets them in `clusters/kops/mise.toml`.

        KOPS_STATE_STORE is not read: it is built from the bucket, so a stale value in the shell cannot point the
        clusters at a different bucket than the one that is checked and created.
        """
        bucket = environ.get("ITBENCH_CLUSTER_BUCKET", "")
        if not bucket:
            raise ConfigError(
                "ITBENCH_CLUSTER_BUCKET is not set. Set it to the name of your S3 state bucket in .env.kops, "
                "then run this through mise: mise run <task> from clusters/kops."
            )
        region = environ.get("AWS_REGION") or aws.configured_region()
        if not region:
            raise ConfigError(
                "No AWS region is set. Set AWS_REGION in .env.kops, or set a default region with: aws configure"
            )
        name_prefix = environ.get("ITBENCH_CLUSTER_NAME_PREFIX") or DEFAULT_NAME_PREFIX
        match target:
            case Target.ENVIRONMENT_CLUSTER:
                environments = 1
            case Target.ORCHESTRATOR_CLUSTER:
                environments = 0
            case Target.ENVIRONMENT_ORCHESTRATOR_STACK:
                environments = _integer(environ, "ITBENCH_CLUSTER_ENVIRONMENTS", DEFAULT_ENVIRONMENTS, minimum=0)
                # A stack is always new clusters: its names never match a standalone cluster's, so it can neither
                # take one over nor delete one.
                name_prefix = f"{name_prefix}-stack"
        return cls(
            bucket=bucket,
            environments=environments,
            kubernetes_version=environ.get("ITBENCH_CLUSTER_KUBERNETES_VERSION") or None,
            name_prefix=name_prefix,
            orchestrator=target is not Target.ENVIRONMENT_CLUSTER,
            parallelism=_integer(environ, "ITBENCH_CLUSTER_PARALLELISM", DEFAULT_PARALLELISM, minimum=1),
            region=region,
            zone=environ.get("ITBENCH_CLUSTER_ZONE") or None,
        )

    @property
    def state_store(self) -> str:
        """The kOps state store: the bucket as an S3 URL."""
        return f"{aws.STATE_STORE_PREFIX}{self.bucket}"

    def cluster_specs(self) -> list[ClusterSpec]:
        """The orchestrator (if enabled) followed by the numbered environment clusters."""
        specs: list[ClusterSpec] = []
        if self.orchestrator:
            specs.append(
                ClusterSpec(
                    control_plane_instance_types=aws.ORCHESTRATOR_CONTROL_PLANE_INSTANCE_TYPES,
                    name=f"{self.name_prefix}-orchestrator-{aws.CLUSTER_NAME_SUFFIX}",
                    role=ClusterRole.ORCHESTRATOR,
                    worker_instance_types=aws.ORCHESTRATOR_WORKER_INSTANCE_TYPES,
                    workers=aws.ORCHESTRATOR_WORKERS,
                )
            )
        specs.extend(
            ClusterSpec(
                control_plane_instance_types=aws.ENVIRONMENT_CONTROL_PLANE_INSTANCE_TYPES,
                name=f"{self.name_prefix}-environment-{index}-{aws.CLUSTER_NAME_SUFFIX}",
                role=ClusterRole.ENVIRONMENT,
                worker_instance_types=aws.ENVIRONMENT_WORKER_INSTANCE_TYPES,
                workers=aws.ENVIRONMENT_WORKERS,
            )
            for index in range(1, self.environments + 1)
        )
        return specs


def _integer(environ: Mapping[str, str], name: str, default: int, *, minimum: int) -> int:
    """Read an integer environment variable, with a default and a lower bound."""
    raw = environ.get(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ConfigError(f"{name} must be an integer, got '{raw}'.") from error
    if value < minimum:
        raise ConfigError(f"{name} must be at least {minimum}, got {value}.")
    return value
