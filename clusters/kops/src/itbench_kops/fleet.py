"""Running one action per cluster in a bounded thread pool, and reporting the outcome."""

import logging

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from itbench_kops.deployment import ClusterSpec
from itbench_kops.errors import CLIError
from itbench_kops.log import ClusterLogger

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, order=True, slots=True)
class Failure:
    """One cluster that an action failed for."""

    cluster: str
    error: str


def run(specs: Sequence[ClusterSpec], action: Callable[[ClusterSpec], None], parallelism: int) -> list[Failure]:
    """Run `action` for every spec in a bounded thread pool. One failing cluster does not stop the others."""
    failures: list[Failure] = []

    def guarded(spec: ClusterSpec) -> None:
        try:
            action(spec)
        except CLIError as error:
            ClusterLogger(spec.name).error("FAILED")
            failures.append(Failure(spec.name, str(error)))  # list.append is atomic, so no lock is needed
        except Exception as error:
            # Not an error the tool expects, so it is a bug: keep the traceback.
            ClusterLogger(spec.name).exception("FAILED with an unexpected error")
            failures.append(Failure(spec.name, f"{type(error).__name__}: {error}"))

    with ThreadPoolExecutor(max_workers=max(1, min(parallelism, len(specs)))) as pool:
        list(pool.map(guarded, specs))
    return failures


def report(failures: Sequence[Failure], total: int, verb: str) -> int:
    """Log the outcome for the whole fleet and return the exit code: 0 if every cluster succeeded, otherwise 1."""
    if not failures:
        LOGGER.info("All %d cluster(s) %s.", total, verb)
        return 0
    LOGGER.error("%d of %d cluster(s) failed:", len(failures), total)
    for failure in sorted(failures):
        LOGGER.error("- %s\n%s", failure.cluster, failure.error)
    return 1
