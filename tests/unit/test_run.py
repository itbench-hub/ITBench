"""Tests for itbench.run."""

import uuid

from pathlib import Path

import pytest

from itbench.run import DEFAULT_RUN_ID, DEFAULT_SCENARIO_NAME, ITBenchRun, ITBenchTrial


def test_default_run_is_the_nil_uuid() -> None:
    assert str(DEFAULT_RUN_ID) == "00000000-0000-0000-0000-000000000000"


def test_run_defaults_to_the_default_run_and_scenario(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path)

    assert run.id == DEFAULT_RUN_ID
    assert run.scenario is None
    assert run.scenario_name == DEFAULT_SCENARIO_NAME
    assert run.directory == tmp_path / str(DEFAULT_RUN_ID) / "default"


def test_run_directory_uses_the_scenario_id(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=63)

    assert run.scenario_name == "63"
    assert run.directory == tmp_path / str(run.id) / "63"


def test_new_run_has_a_new_id_and_creates_nothing(tmp_path: Path) -> None:
    first = ITBenchRun.new(tmp_path, 5)
    second = ITBenchRun.new(tmp_path, 5)

    assert first.id != second.id
    assert first.scenario == 5
    assert list(tmp_path.iterdir()) == []


def test_trial_is_below_the_run_directory(tmp_path: Path) -> None:
    trial = ITBenchRun(tmp_path, scenario=5).trial(3)

    assert trial.number == 3
    assert trial.directory == trial.run.directory / "3"
    assert not trial.directory.exists()


def test_trial_defaults_to_the_first(tmp_path: Path) -> None:
    assert ITBenchRun(tmp_path).trial().number == 1


@pytest.mark.parametrize("number", [0, -1])
def test_trial_number_starts_at_one(tmp_path: Path, number: int) -> None:
    with pytest.raises(ValueError, match="starts at 1"):
        ITBenchRun(tmp_path).trial(number)


def test_trials_lists_the_numbered_directories_in_order(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=5)
    for name in ("10", "2", "notes"):
        (run.directory / name).mkdir(parents=True)
    (run.directory / "3").write_text("a file", encoding="utf-8")

    assert [trial.number for trial in run.trials()] == [2, 10]


def test_trials_is_empty_without_a_run_directory(tmp_path: Path) -> None:
    assert ITBenchRun(tmp_path).trials() == []


def test_next_trial_follows_the_last_one_on_disk(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=5)

    assert run.next_trial().number == 1

    (run.directory / "4").mkdir(parents=True)

    assert run.next_trial().number == 5


def test_add_trial_creates_the_next_trial(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=5)

    first = run.add_trial()
    second = run.add_trial()

    assert (first.number, second.number) == (1, 2)
    assert first.passwords_directory.is_dir()
    assert second.invocations_directory.is_dir()


def test_add_trial_creates_the_given_number(tmp_path: Path) -> None:
    trial = ITBenchRun(tmp_path, scenario=5).add_trial(7)

    assert trial.number == 7
    assert trial.directory.is_dir()


def test_run_remove_deletes_the_scenario_and_the_empty_run_directory(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=5)
    run.add_trial()

    assert run.remove() is True
    assert not run.directory.exists()
    assert not run.directory.parent.exists()


def test_run_remove_keeps_the_run_directory_when_another_scenario_remains(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=5)
    other = ITBenchRun(tmp_path, id=run.id, scenario=6)
    run.add_trial()
    other.add_trial()

    assert run.remove() is True
    assert other.directory.is_dir()


def test_run_remove_reports_a_missing_run(tmp_path: Path) -> None:
    assert ITBenchRun(tmp_path, scenario=5).remove() is False


def test_trial_directories_are_hidden_below_the_trial(tmp_path: Path) -> None:
    trial = ITBenchRun(tmp_path, scenario=5).trial(2)

    assert trial.ansible_directory == trial.directory / ".ansible"
    assert trial.invocations_directory == trial.directory / ".ansible" / "invocations"
    assert trial.passwords_directory == trial.directory / ".ansible" / "passwords"


def test_trial_ensure_creates_the_ansible_directories(tmp_path: Path) -> None:
    trial = ITBenchRun(tmp_path, scenario=5).trial(2)

    assert trial.ensure() == trial.directory
    assert trial.invocations_directory.is_dir()
    assert trial.passwords_directory.is_dir()


def test_trial_ensure_can_run_twice(tmp_path: Path) -> None:
    trial = ITBenchRun(tmp_path).trial()

    trial.ensure()
    trial.ensure()

    assert trial.directory.is_dir()


def test_trial_variables_name_the_trial(tmp_path: Path) -> None:
    run_id = uuid.uuid4()
    trial = ITBenchRun(tmp_path, id=run_id, scenario=5).trial(2)

    assert trial.variables() == {
        "trial_directory": str(tmp_path / str(run_id) / "5" / "2"),
        "trial_number": 2,
        "trial_run_id": str(run_id),
        "trial_scenario": "5",
    }


def test_trial_variables_of_the_default_run(tmp_path: Path) -> None:
    variables = ITBenchRun(tmp_path).trial().variables()

    assert variables["trial_run_id"] == str(DEFAULT_RUN_ID)
    assert variables["trial_scenario"] == "default"
    assert variables["trial_number"] == 1


def test_trial_remove_deletes_the_trial_only(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=5)
    first = run.add_trial()
    second = run.add_trial()

    assert first.remove() is True
    assert not first.directory.exists()
    assert second.directory.is_dir()


def test_trial_remove_reports_a_missing_trial(tmp_path: Path) -> None:
    assert ITBenchRun(tmp_path).trial().remove() is False


def test_a_trial_holds_its_run(tmp_path: Path) -> None:
    run = ITBenchRun(tmp_path, scenario=5)

    assert ITBenchTrial(run=run, number=2).run is run
