"""Tests for the ``namespace_memory_quota`` filter of the faults role."""

import importlib.util

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from ansible.errors import AnsibleFilterError

PLUGIN_PATH = Path(__file__).parents[3] / "project/roles/faults/filter_plugins/namespace_memory_quota.py"
MEBIBYTE = 1024 * 1024


def _load_plugin() -> ModuleType:
    spec = importlib.util.spec_from_file_location("namespace_memory_quota", PLUGIN_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plugin = _load_plugin()
namespace_memory_quota = plugin.namespace_memory_quota


def _container(requests: str | None = None, limits: str | None = None) -> dict[str, Any]:
    resources: dict[str, Any] = {}
    if requests is not None:
        resources["requests"] = {"memory": requests}
    if limits is not None:
        resources["limits"] = {"memory": limits}
    return {"resources": resources}


def _pod(
    containers: list[dict[str, Any]], init_containers: list[dict[str, Any]] | None = None, phase: str = "Running"
) -> dict[str, Any]:
    spec: dict[str, Any] = {"containers": containers}
    if init_containers is not None:
        spec["initContainers"] = init_containers
    return {"spec": spec, "status": {"phase": phase}}


def test_quota_is_80_percent_of_the_requests() -> None:
    pods = [_pod([_container("512Mi")]), _pod([_container("512Mi")])]

    assert namespace_memory_quota(pods) == 1024 * MEBIBYTE * 8 // 10


def test_quota_sums_the_containers_of_a_pod() -> None:
    assert namespace_memory_quota([_pod([_container("100Mi"), _container("150Mi")])]) == 250 * MEBIBYTE * 8 // 10


@pytest.mark.parametrize(
    ("memory", "expected"),
    [("1Gi", 858993459), ("1G", 800000000), ("1000M", 800000000), ("1024Ki", 838860), ("1000", 800)],
)
def test_quota_parses_the_quantity_suffixes(memory: str, expected: int) -> None:
    assert namespace_memory_quota([_pod([_container(memory)])]) == expected


def test_quota_uses_the_limit_of_a_container_without_a_request() -> None:
    assert namespace_memory_quota([_pod([_container(limits="200Mi")])]) == 200 * MEBIBYTE * 8 // 10


def test_quota_counts_a_container_without_request_or_limit_as_nothing() -> None:
    pods = [_pod([_container("100Mi"), {"name": "bare"}]), _pod([{"name": "bare"}])]

    assert namespace_memory_quota(pods) == 100 * MEBIBYTE * 8 // 10


def test_quota_uses_the_largest_init_container_when_it_is_larger_than_the_containers() -> None:
    pod = _pod([_container("100Mi")], init_containers=[_container("100Mi"), _container("300Mi")])

    assert namespace_memory_quota([pod]) == 300 * MEBIBYTE * 8 // 10


def test_quota_ignores_init_containers_that_are_smaller_than_the_containers() -> None:
    pod = _pod([_container("300Mi")], init_containers=[_container("100Mi")])

    assert namespace_memory_quota([pod]) == 300 * MEBIBYTE * 8 // 10


@pytest.mark.parametrize("phase", ["Succeeded", "Failed"])
def test_quota_ignores_pods_that_have_ended(phase: str) -> None:
    pods = [_pod([_container("100Mi")]), _pod([_container("900Mi")], phase=phase)]

    assert namespace_memory_quota(pods) == 100 * MEBIBYTE * 8 // 10


def test_quota_counts_pending_pods() -> None:
    assert namespace_memory_quota([_pod([_container("100Mi")], phase="Pending")]) == 100 * MEBIBYTE * 8 // 10


@pytest.mark.parametrize(
    "pods",
    [
        [],
        [_pod([{"name": "bare"}])],
        [_pod([_container("900Mi")], phase="Succeeded")],
    ],
)
def test_quota_raises_when_no_pod_requests_memory(pods: list[dict[str, Any]]) -> None:
    with pytest.raises(AnsibleFilterError, match="request no memory"):
        namespace_memory_quota(pods)


def test_filter_module_registers_the_filter() -> None:
    assert plugin.FilterModule().filters() == {"namespace_memory_quota": namespace_memory_quota}
