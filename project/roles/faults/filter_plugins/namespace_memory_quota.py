"""Ansible filter that sizes a memory quota from the pods of a namespace, for fault injections."""

from decimal import Decimal
from typing import Any

from ansible.errors import AnsibleFilterError
from kubernetes.utils.quantity import parse_quantity

QUOTA_SHARE = Decimal("0.8")
TERMINAL_PHASES = ("Succeeded", "Failed")


def _memory(container: dict[str, Any]) -> Decimal:
    """Memory in bytes that Kubernetes counts for a container: its request, else its limit, else nothing."""
    resources = container.get("resources") or {}
    value = (resources.get("requests") or {}).get("memory") or (resources.get("limits") or {}).get("memory")
    return Decimal(parse_quantity(value)) if value else Decimal(0)


def namespace_memory_quota(pods: list[dict[str, Any]]) -> int:
    """Return 80% of the memory, in bytes, that the pods of a namespace request now.

    The memory is counted as Kubernetes counts it for a quota: pods that are Succeeded or Failed do not count; a
    container without a memory request uses its memory limit, and counts nothing without either; a pod needs the larger
    of the sum of its containers and its largest init container.
    Raises ``AnsibleFilterError`` when no pod requests memory, so a quota of zero is never created.
    """
    total = Decimal(0)
    for pod in pods:
        if (pod.get("status") or {}).get("phase") in TERMINAL_PHASES:
            continue
        spec = pod.get("spec") or {}
        containers = sum((_memory(container) for container in spec.get("containers") or []), Decimal(0))
        init_containers = max(
            (_memory(container) for container in spec.get("initContainers") or []), default=Decimal(0)
        )
        total += max(containers, init_containers)

    if total == 0:
        message = "The pods of the namespace request no memory, so the quota cannot be sized from them"
        raise AnsibleFilterError(message)
    return int(total * QUOTA_SHARE)


class FilterModule:
    """Register the quota filters of the faults role."""

    def filters(self) -> dict[str, object]:
        return {"namespace_memory_quota": namespace_memory_quota}
