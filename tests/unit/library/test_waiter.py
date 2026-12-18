"""Tests for the collection of built-in waiters."""

from collections.abc import Mapping

from itbench.library.waiter import waiter_collection
from itbench.models.entries.waiter import ITBenchWaiter


def test_the_collection_has_every_builtin_waiter() -> None:
    assert isinstance(waiter_collection, Mapping)
    assert set(waiter_collection) == {
        "delete-workload-pods",
        "pause-execution",
        "restart-kubernetes-workload",
        "scale-kubernetes-workload",
        "unassign-workload-container-resource-limits",
    }


def test_each_waiter_is_keyed_by_its_id() -> None:
    for waiter_id, waiter in waiter_collection.items():
        assert waiter.id == waiter_id
        assert isinstance(waiter, ITBenchWaiter)
