"""The three things the tool does to a deployment. Each returns the process exit code."""

import logging

from itbench_kops import fleet, paths
from itbench_kops.aws import AWS, S3Bucket
from itbench_kops.deployment import ClusterRole, ClusterSpec, Deployment
from itbench_kops.errors import AWSError, KOpsError
from itbench_kops.itbench import ITBench
from itbench_kops.kops_client import KOps
from itbench_kops.log import ClusterLogger
from itbench_kops.quotas import QuotaCheck

LOGGER = logging.getLogger(__name__)


class Runner:
    """A deployment, and the AWS account, state bucket and kOps that its clusters are created in.

    Nothing but the deployment is needed: the rest is built for real, from one AWS session shared by everything
    that needs it. Tests pass their own in.
    """

    def __init__(
        self,
        deployment: Deployment,
        *,
        account: AWS | None = None,
        bucket: S3Bucket | None = None,
        itbench: ITBench | None = None,
        kops_client: KOps | None = None,
        quotas: QuotaCheck | None = None,
    ) -> None:
        self.account = account or AWS(deployment.region)
        self.bucket = bucket or S3Bucket(self.account, deployment.bucket)
        self.deployment = deployment
        self.itbench = itbench or ITBench()
        self.kops_client = kops_client or KOps(
            deployment.state_store, paths.kubeconfig_directory(), deployment.kubernetes_version
        )
        self.quotas = quotas or QuotaCheck(self.account)

    def create(self) -> int:
        """Create the clusters, wait for them to validate, export their kubeconfigs and configure the environments.

        A cluster that is already in the state store is not created again: it is updated, validated, exported and
        configured, so a run that failed half way can be repeated. Before anything is created, the account's quotas
        must have room for the clusters that are new.
        """
        specs = self.deployment.cluster_specs()
        zone = self.account.resolve_zone(self.deployment.zone)
        owner = self.account.caller_arn()
        # Without a state bucket nothing exists yet. The bucket is only created once the quotas have been checked.
        existing = self.kops_client.list_clusters() if self.bucket.exists() else set()
        self.quotas.preflight([spec for spec in specs if spec.name not in existing])
        self.bucket.create()
        LOGGER.info(
            "Creating %d cluster(s) in %s with up to %d at a time (%d already exist).",
            len(specs),
            zone,
            self.deployment.parallelism,
            sum(spec.name in existing for spec in specs),
        )
        failures = fleet.run(
            specs,
            lambda spec: self._create(spec, zone, owner, exists=spec.name in existing),
            self.deployment.parallelism,
        )
        return fleet.report(failures, len(specs), "created and validated")

    def _create(self, spec: ClusterSpec, zone: str, owner: str, *, exists: bool) -> None:
        """Create one cluster. An environment cluster is then configured with `itbench configure environment`."""
        self.kops_client.create(spec, zone, owner, exists=exists)
        if spec.role is ClusterRole.ENVIRONMENT:
            self.itbench.configure_environment(spec, self.kops_client.kubeconfig_path(spec))

    def delete(self) -> int:
        """Delete the clusters that exist, including their VPCs. The state bucket must already exist."""
        specs = self.deployment.cluster_specs()
        self.bucket.require()
        existing = self.kops_client.list_clusters()
        present = [spec for spec in specs if spec.name in existing]
        for spec in specs:
            if spec.name not in existing:
                ClusterLogger(spec.name).info("not found, nothing to delete")
        if not present:
            return 0
        failures = fleet.run(present, self._delete, self.deployment.parallelism)
        return fleet.report(failures, len(present), "deleted")

    def _delete(self, spec: ClusterSpec) -> None:
        """Delete one cluster. If kOps fails with GuardDuty resources in the way, the error says how to remove them."""
        try:
            self.kops_client.delete(spec)
        except KOpsError as error:
            if advice := self._guardduty_advice(spec):
                raise KOpsError(f"{error}\n{advice}") from error
            raise

    def _guardduty_advice(self, spec: ClusterSpec) -> str:
        """How to remove what GuardDuty left in the cluster's VPCs, or "" if there is none or it cannot be looked up.

        This only explains a failure that already happened, so a failing lookup must not hide the kOps error.
        """
        try:
            found = self.account.guardduty_resources(spec.short_name)
        except AWSError as error:
            LOGGER.debug("Could not look for GuardDuty resources: %s", error)
            return ""
        return "\n".join(resources.cleanup_text() for resources in found)

    def export(self) -> int:
        """Export an admin kubeconfig for each cluster. The state bucket must already exist."""
        specs = self.deployment.cluster_specs()
        self.bucket.require()
        failures = fleet.run(specs, self.kops_client.export_kubeconfig, self.deployment.parallelism)
        return fleet.report(failures, len(specs), "exported")
