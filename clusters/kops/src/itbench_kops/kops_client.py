"""Running kOps: one `KOps` object per state store, with an action for each thing done to a cluster."""

import json
import os
import subprocess
import threading
import time

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from itbench_kops import aws
from itbench_kops.deployment import ClusterSpec
from itbench_kops.errors import KOpsError
from itbench_kops.log import ClusterLogger

DEFAULT_TIMEOUT_SECONDS = 5 * 60
DELETE_TIMEOUT_SECONDS = 15 * 60
HEARTBEAT_SECONDS = 60
UPDATE_TIMEOUT_SECONDS = 15 * 60
VALIDATE_TIMEOUT_SECONDS = 30 * 60
VALIDATE_WAIT = "20m"

# How long `kops delete cluster` retries before it gives up. Its default is 10 minutes. A delete that is blocked by
# something kOps does not own (see GuardDutyResources) never ends, so a shorter wait reports that sooner. The delete
# can be repeated, so giving up early only costs a second run.
DELETE_WAIT = "5m"

# What `kops get clusters` prints, with exit code 1 like any other failure, when the state store holds no clusters.
NO_CLUSTERS_MESSAGE = "no clusters found"

# Cilium is hard-coded. These are the settings the old playbook applied with `kops edit cluster --set`.
CILIUM_SETTINGS = (
    "spec.networking.cilium.cniExclusive=false",
    "spec.networking.cilium.bpfLBSock=true",
    "spec.networking.cilium.bpfLBSockHostNSOnly=true",
)


@contextmanager
def heartbeat(logger: ClusterLogger, message: str, interval: float = HEARTBEAT_SECONDS) -> Iterator[None]:
    """Log a line every `interval` seconds, so a quiet kops command is not mistaken for a hang."""
    stop = threading.Event()
    started = time.monotonic()

    def beat() -> None:
        while not stop.wait(interval):
            logger.info("%s (%ds elapsed)", message, int(time.monotonic() - started))

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


class KOps:
    """The kops binary, run against one state store. Safe to share between threads: it holds no mutable state."""

    def __init__(self, state_store: str, kubeconfig_directory: Path, kubernetes_version: str | None = None) -> None:
        self.kubeconfig_directory = kubeconfig_directory
        self.kubernetes_version = kubernetes_version
        self.state_store = state_store

    def kubeconfig_path(self, spec: ClusterSpec) -> Path:
        return self.kubeconfig_directory / spec.name

    def create_arguments(self, spec: ClusterSpec, zone: str, owner: str) -> list[str]:
        """Arguments for `kops create cluster ... --dry-run -o yaml`.

        There is no network, subnet or SSH key argument: kOps creates the network itself and no SSH key is needed.
        A comma separated list of machine types makes kOps use a mixed instance policy, in the order given.
        """
        args = [
            "create",
            "cluster",
            spec.name,
            "--cloud",
            "aws",
            "--zones",
            zone,
            "--control-plane-size",
            ",".join(spec.control_plane_instance_types),
            "--control-plane-count",
            str(aws.CONTROL_PLANES),
            "--node-size",
            ",".join(spec.worker_instance_types),
            "--node-count",
            str(spec.workers),
            "--networking",
            "cilium",
            "--channel",
            "stable",
            "--cloud-labels",
            spec.cloud_labels(owner),
        ]
        if self.kubernetes_version:
            args.extend(["--kubernetes-version", self.kubernetes_version])
        for setting in CILIUM_SETTINGS:
            args.extend(["--set", setting])
        args.extend(["--dry-run", "-o", "yaml"])
        return args

    def list_clusters(self) -> set[str]:
        """The names of every cluster in the state store. A state store without clusters is not an error."""
        try:
            output = self._check(["get", "clusters", "-o", "json"])
        except KOpsError as error:
            if NO_CLUSTERS_MESSAGE in str(error):
                return set()
            raise
        if not output.strip():
            return set()
        try:
            return {item["metadata"]["name"] for item in json.loads(output)}
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise KOpsError(f"Could not read the output of kops get clusters: {error}") from error

    def create(self, spec: ClusterSpec, zone: str, owner: str, *, exists: bool) -> None:
        """Create the cluster, or carry on with one that is already in the state store, then validate and export it."""
        logger = ClusterLogger(spec.name)
        if exists:
            logger.info("already in the state store, continuing with its stored configuration")
        else:
            logger.info("generating cluster manifest")
            manifest = self._check(self.create_arguments(spec, zone, owner))
            logger.info("storing cluster manifest in the state store")
            self._check(["create", "-f", "-"], stdin=manifest)
        logger.info("building cluster (kops update cluster)")
        with heartbeat(logger, "still building"):
            self._check(
                ["update", "cluster", "--name", spec.name, "--yes", "--create-kube-config=false"],
                timeout=UPDATE_TIMEOUT_SECONDS,
            )
        self.validate(spec)
        self.export_kubeconfig(spec)

    def delete(self, spec: ClusterSpec) -> None:
        logger = ClusterLogger(spec.name)
        logger.info("deleting cluster")
        with heartbeat(logger, "still deleting"):
            self._check(
                ["delete", "cluster", "--name", spec.name, "--yes", "--wait", DELETE_WAIT],
                timeout=DELETE_TIMEOUT_SECONDS,
            )
        logger.info("deleted")

    def validate(self, spec: ClusterSpec) -> None:
        logger = ClusterLogger(spec.name)
        logger.info("validating cluster (kops validate cluster --wait %s)", VALIDATE_WAIT)
        with heartbeat(logger, "still validating"):
            self._check(
                ["validate", "cluster", "--name", spec.name, "--wait", VALIDATE_WAIT],
                timeout=VALIDATE_TIMEOUT_SECONDS,
            )
        logger.info("valid")

    def export_kubeconfig(self, spec: ClusterSpec) -> None:
        self.kubeconfig_directory.mkdir(parents=True, exist_ok=True)
        path = self.kubeconfig_path(spec)
        self._check(["export", "kubecfg", "--name", spec.name, "--admin", "--kubeconfig", str(path)])
        ClusterLogger(spec.name).info("kubeconfig: export KUBECONFIG=%s", path)

    def _run(
        self, args: Sequence[str], *, stdin: str | None = None, timeout: int = DEFAULT_TIMEOUT_SECONDS
    ) -> subprocess.CompletedProcess[str]:
        """Run kops against the state store, which it reads from its environment."""
        env = {**os.environ, "KOPS_STATE_STORE": self.state_store}
        try:
            return subprocess.run(
                ["kops", *args], input=stdin, capture_output=True, text=True, timeout=timeout, env=env
            )
        except FileNotFoundError as error:
            raise KOpsError(
                "The 'kops' binary was not found. Run this through mise: mise run <task> from clusters/kops."
            ) from error
        except subprocess.TimeoutExpired as error:
            raise KOpsError(f"Timed out after {timeout}s: kops {' '.join(args[:2])}") from error

    def _check(self, args: Sequence[str], *, stdin: str | None = None, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> str:
        """Run kops and return its stdout. A non-zero exit raises KOpsError.

        The error shows the tail of stdout followed by stderr: `kops validate cluster` prints its table to stdout.
        """
        result = self._run(args, stdin=stdin, timeout=timeout)
        if result.returncode != 0:
            output = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
            tail = "\n".join(output.splitlines()[-15:])
            raise KOpsError(f"kops {' '.join(args[:2])} failed (exit {result.returncode}):\n{tail}")
        return result.stdout
