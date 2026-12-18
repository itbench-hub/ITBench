"""The built-in waiters of ITBench."""

from collections.abc import Iterator, Mapping

from itbench.models.entries.waiter import (
    ITBenchWaiter,
    WaiterDeleteWorkloadPods,
    WaiterPauseExecution,
    WaiterRestartKubernetesWorkload,
    WaiterScaleKubernetesWorkload,
    WaiterUnassignWorkloadContainerResourceLimits,
)
from itbench.models.kubernetes import KubernetesWorkload


class ITBenchWaiterCollection(Mapping[str, ITBenchWaiter]):
    """The waiters that ITBench provides, keyed by waiter id.

    It reads like a library, but the waiters are code, so there is no directory to load them from.
    """

    def __init__(self) -> None:
        self._waiters: dict[str, ITBenchWaiter] = {
            "delete-workload-pods": WaiterDeleteWorkloadPods(
                description="Deletes all the pods associated with a Kubernetes workload.",
                name="Delete Workload Pods",
                workload=KubernetesWorkload(
                    kind="Deployment",
                    name="<workload-name>",
                    namespace="<namespace>",
                ),
            ),
            "pause-execution": WaiterPauseExecution(
                description="Pauses for the requested number of seconds.",
                name="Pause Execution",
            ),
            "restart-kubernetes-workload": WaiterRestartKubernetesWorkload(
                description="Waits for a Kubernetes workload to be restarted.",
                name="Restart Kubernetes Workload",
                workload=KubernetesWorkload(
                    kind="Deployment",
                    name="<workload-name>",
                    namespace="<namespace>",
                ),
            ),
            "scale-kubernetes-workload": WaiterScaleKubernetesWorkload(
                description="Waits for a Kubernetes workload to scale to the requested number of replicas.",
                name="Scale Kubernetes Workload",
                workload=KubernetesWorkload(
                    kind="Deployment",
                    name="<workload-name>",
                    namespace="<namespace>",
                ),
            ),
            "unassign-workload-container-resource-limits": WaiterUnassignWorkloadContainerResourceLimits(
                description="Removes the resource limits of a container in a Kubernetes workload.",
                name="Unassign Workload Container Resource Limits",
                container="<container-name>",
                workload=KubernetesWorkload(
                    kind="Deployment",
                    name="<workload-name>",
                    namespace="<namespace>",
                ),
            ),
        }

    def __getitem__(self, key: str) -> ITBenchWaiter:
        return self._waiters[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._waiters)

    def __len__(self) -> int:
        return len(self._waiters)


waiter_collection = ITBenchWaiterCollection()
