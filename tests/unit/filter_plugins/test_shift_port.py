"""Tests for the ``shift_port`` filter of the faults role."""

import importlib.util

from pathlib import Path
from types import ModuleType

import pytest

from ansible.errors import AnsibleFilterError

PLUGIN_PATH = Path(__file__).parents[3] / "project/roles/faults/filter_plugins/shift_port.py"
SEEDS = [f"1700000000-0-{index}-modified-target-port-kubernetes-service" for index in range(500)]


def _load_plugin() -> ModuleType:
    spec = importlib.util.spec_from_file_location("shift_port", PLUGIN_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plugin = _load_plugin()
shift_port = plugin.shift_port


@pytest.mark.parametrize("port", [1, 2, 80, 8080, 65525, 65526, 65530, 65535])
def test_shift_stays_in_range_and_moves_by_one_to_ten(port: int) -> None:
    for seed in SEEDS:
        result = shift_port(port, seed)

        assert isinstance(result, int)
        assert 1 <= result <= 65535
        assert 1 <= abs(result - port) <= 10


def test_shift_goes_up_by_every_amount_from_one_to_ten() -> None:
    assert {shift_port(8080, seed) - 8080 for seed in SEEDS} == set(range(1, 11))


def test_shift_goes_down_at_the_highest_port() -> None:
    assert all(shift_port(65535, seed) < 65535 for seed in SEEDS)


def test_shift_accepts_a_numeric_string() -> None:
    assert shift_port("8080", SEEDS[0]) == shift_port(8080, SEEDS[0])


def test_shift_is_deterministic_for_a_seed() -> None:
    assert len({shift_port(8080, SEEDS[0]) for _ in range(20)}) == 1


def test_shift_can_differ_between_seeds() -> None:
    assert len({shift_port(8080, seed) for seed in SEEDS}) > 1


@pytest.mark.parametrize("value", ["http", "", "0", 0, "65536", -1, "80.5", None])
def test_shift_raises_for_a_value_that_is_not_a_port(value: object) -> None:
    with pytest.raises(AnsibleFilterError, match="Cannot shift"):
        shift_port(value, SEEDS[0])


def test_filter_module_registers_the_filter() -> None:
    assert plugin.FilterModule().filters() == {"shift_port": shift_port}
