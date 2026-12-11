"""Running the ITBench CLI of the repository root, which is a separate project with its own Python."""

import os
import subprocess
import threading

from collections.abc import Sequence
from pathlib import Path

from itbench_kops import paths
from itbench_kops.deployment import ClusterSpec
from itbench_kops.errors import ITBenchError
from itbench_kops.log import ClusterLogger

# The first run also builds the root project's environment, so this is longer than any kops step.
CONFIGURE_TIMEOUT_SECONDS = 10 * 60


class ITBench:
    """The `itbench` command of the repository root, run through mise so that it gets the root's Python and uv."""

    def __init__(self, repository: Path | None = None) -> None:
        self.repository = repository or paths.repository_directory()
        # Clusters are handled in parallel, and the first `uv run` builds the root project's environment. Two of them
        # doing that at once could corrupt it, and a configure step is short once the environment exists.
        self._lock = threading.Lock()

    def configure_environment(self, spec: ClusterSpec, kubeconfig: Path) -> None:
        """Run `itbench configure environment` against the cluster, which taints its sandbox worker nodes."""
        ClusterLogger(spec.name).info("configuring environment (itbench configure environment)")
        self._check(["itbench", "configure", "environment", "--kubeconfig", str(kubeconfig)])
        ClusterLogger(spec.name).info("environment configured")

    def _check(self, args: Sequence[str], *, timeout: int = CONFIGURE_TIMEOUT_SECONDS) -> None:
        """Run `itbench` in the repository root. A non-zero exit raises ITBenchError with the tail of its output."""
        command = ["mise", "exec", "--", "uv", "run", "--no-dev", *args]
        # The kops virtual environment is not the root project's, and uv warns about the mismatch.
        env = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
        try:
            with self._lock:
                result = subprocess.run(
                    command, cwd=self.repository, capture_output=True, text=True, timeout=timeout, env=env
                )
        except FileNotFoundError as error:
            raise ITBenchError("The 'mise' binary was not found. Run this through mise: mise run <task>.") from error
        except subprocess.TimeoutExpired as error:
            raise ITBenchError(f"Timed out after {timeout}s: {' '.join(args[:3])}") from error
        if result.returncode != 0:
            output = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
            tail = "\n".join(output.splitlines()[-15:])
            raise ITBenchError(f"{' '.join(args[:3])} failed (exit {result.returncode}):\n{tail}")
