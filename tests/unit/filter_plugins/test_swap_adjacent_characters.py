"""Tests for the ``swap_adjacent_characters`` filter of the faults role."""

import importlib.util

from pathlib import Path
from types import ModuleType

import pytest

from ansible.errors import AnsibleFilterError

PLUGIN_PATH = Path(__file__).parents[3] / "project/roles/faults/filter_plugins/swap_adjacent_characters.py"
SEEDS = [f"1700000000-0-{index}-modified-target-port-kubernetes-service" for index in range(50)]
VALUES = ["frontend-proxy", "http", "/healthz", "ip-10-0-1-5.ec2.internal", "aws-gp2", "ab"]


def _load_plugin() -> ModuleType:
    spec = importlib.util.spec_from_file_location("swap_adjacent_characters", PLUGIN_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plugin = _load_plugin()
swap_adjacent_characters = plugin.swap_adjacent_characters


@pytest.mark.parametrize("value", VALUES)
def test_swap_keeps_length_and_differs_from_the_original(value: str) -> None:
    for seed in SEEDS:
        result = swap_adjacent_characters(value, seed)

        assert len(result) == len(value)
        assert result != value
        assert sorted(result) == sorted(value)


def test_swap_changes_exactly_two_neighbouring_characters() -> None:
    value = "frontend-proxy"

    for seed in SEEDS:
        result = swap_adjacent_characters(value, seed)
        changed = [index for index, (new, old) in enumerate(zip(result, value, strict=True)) if new != old]

        assert len(changed) == 2
        assert changed[1] == changed[0] + 1


def test_swap_is_deterministic_for_a_seed() -> None:
    results = {swap_adjacent_characters("frontend-proxy", SEEDS[0]) for _ in range(20)}

    assert len(results) == 1


def test_swap_accepts_an_integer_seed() -> None:
    first = swap_adjacent_characters("frontend-proxy", 1700000000)
    second = swap_adjacent_characters("frontend-proxy", 1700000000)

    assert first == second
    assert first != "frontend-proxy"


def test_swap_can_differ_between_seeds() -> None:
    results = {swap_adjacent_characters("frontend-proxy", seed) for seed in SEEDS}

    assert len(results) > 1


def test_swap_keeps_the_leading_slash() -> None:
    results = {swap_adjacent_characters("/healthz", seed) for seed in SEEDS}

    assert all(result.startswith("/") for result in results)
    assert "/healthz" not in results
    assert len(results) > 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("aab", {"aba"}),
        ("baa", {"aba"}),
        ("aaab", {"aaba"}),
        ("aabb", {"abab"}),
        ("/aab", {"/aba"}),
    ],
)
def test_swap_skips_equal_neighbours(value: str, expected: set[str]) -> None:
    results = {swap_adjacent_characters(value, seed) for seed in SEEDS}

    assert results == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a-bc", {"ab-c", "a-cb"}),
        ("ab-c", {"ba-c", "a-bc"}),
        ("a.bc", {"ab.c", "a.cb"}),
    ],
)
def test_swap_never_moves_a_dash_or_dot_to_the_start_or_the_end(value: str, expected: set[str]) -> None:
    results = {swap_adjacent_characters(value, seed) for seed in SEEDS}

    assert results == expected


@pytest.mark.parametrize("value", ["", "a", "eeee", "/", "/a", "//", "/aaa"])
def test_swap_raises_when_nothing_can_change(value: str) -> None:
    with pytest.raises(AnsibleFilterError, match="Cannot change"):
        swap_adjacent_characters(value, SEEDS[0])


def test_filter_module_registers_the_filter() -> None:
    assert plugin.FilterModule().filters() == {"swap_adjacent_characters": swap_adjacent_characters}
