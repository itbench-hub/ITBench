"""Tests for itbench.run."""

import dataclasses
import uuid

import pytest

from itbench.run import DEFAULT_RUN_ID, DEFAULT_SCENARIO, ITBenchRun, ITBenchTrial


def test_default_run_is_the_nil_uuid() -> None:
    assert str(DEFAULT_RUN_ID) == "00000000-0000-0000-0000-000000000000"


def test_run_defaults_to_the_default_run_and_scenario() -> None:
    run = ITBenchRun()

    assert run.id == DEFAULT_RUN_ID
    assert run.scenario == DEFAULT_SCENARIO == 0


def test_new_run_has_a_new_id() -> None:
    first = ITBenchRun.new(5)
    second = ITBenchRun.new(5)

    assert first.id != second.id
    assert first.scenario == 5


def test_new_run_defaults_to_the_default_scenario() -> None:
    assert ITBenchRun.new().scenario == DEFAULT_SCENARIO


def test_runs_with_the_same_id_and_scenario_are_equal() -> None:
    run_id = uuid.uuid4()

    assert ITBenchRun(run_id, 5) == ITBenchRun(run_id, 5)
    assert ITBenchRun(run_id, 5) != ITBenchRun(run_id, 6)
    assert len({ITBenchRun(run_id, 5), ITBenchRun(run_id, 5)}) == 1


def test_run_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        ITBenchRun().scenario = 5  # type: ignore[misc]


def test_trial_belongs_to_its_run() -> None:
    run = ITBenchRun(scenario=5)
    trial = run.trial(3)

    assert trial.run is run
    assert trial.number == 3


def test_trial_defaults_to_the_first() -> None:
    assert ITBenchRun().trial().number == 1


@pytest.mark.parametrize("number", [0, -1])
def test_trial_number_starts_at_one(number: int) -> None:
    with pytest.raises(ValueError, match="starts at 1"):
        ITBenchRun().trial(number)


def test_trial_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        ITBenchRun().trial().number = 2  # type: ignore[misc]


def test_trial_variables_name_the_trial() -> None:
    run_id = uuid.uuid4()
    trial = ITBenchRun(id=run_id, scenario=5).trial(2)

    assert trial.variables() == {
        "trial_number": 2,
        "trial_run_id": str(run_id),
        "trial_scenario": "5",
    }


def test_trial_variables_of_the_default_run() -> None:
    variables = ITBenchRun().trial().variables()

    assert variables["trial_run_id"] == str(DEFAULT_RUN_ID)
    assert variables["trial_scenario"] == "0"
    assert variables["trial_number"] == 1


def test_trial_can_be_built_from_a_run() -> None:
    run = ITBenchRun(scenario=5)

    assert ITBenchTrial(run=run, number=2).run is run
