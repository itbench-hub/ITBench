"""Tests for itbench.cli.options."""

import uuid

import click
import pytest

from click.testing import CliRunner

from itbench.cli.options import (
    ScenarioParamType,
    UUIDParamType,
    detail_format_option,
    format_option,
    kubeconfig_option,
    trial_options,
    verbose_option,
)
from itbench.run import DEFAULT_RUN_ID, ITBenchTrial


@pytest.fixture(autouse=True)
def _no_kubeconfig(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBECONFIG", raising=False)


def _trial_command(*, scenario_required: bool = False) -> click.Command:
    @click.command()
    @trial_options(scenario_required=scenario_required)
    def command(trial: ITBenchTrial) -> None:
        click.echo(f"{trial.run.id} {trial.run.scenario} {trial.number}")

    return command


def test_uuid_param_type_returns_a_uuid() -> None:
    value = uuid.uuid4()

    assert UUIDParamType().convert(str(value), None, None) == value
    assert UUIDParamType().convert(value, None, None) == value


def test_uuid_param_type_rejects_other_values() -> None:
    with pytest.raises(click.BadParameter, match="not a valid UUID"):
        UUIDParamType().convert("../etc", None, None)


def test_scenario_param_type_returns_int_for_known_scenario() -> None:
    assert ScenarioParamType().convert("63", None, None) == 63
    assert ScenarioParamType().convert(63, None, None) == 63


def test_scenario_param_type_rejects_unknown_scenario() -> None:
    with pytest.raises(SystemExit) as excinfo:
        ScenarioParamType().convert("9999", None, None)
    assert excinfo.value.code == 1


def test_scenario_param_type_rejects_non_integer() -> None:
    with pytest.raises(click.BadParameter, match="is not a valid integer"):
        ScenarioParamType().convert("abc", None, None)


def test_trial_options_default_to_the_default_trial() -> None:
    result = CliRunner().invoke(_trial_command(), [])

    assert result.exit_code == 0
    assert result.output.strip() == f"{DEFAULT_RUN_ID} 0 1"


def test_trial_options_build_the_trial_from_the_options() -> None:
    run_id = uuid.uuid4()

    result = CliRunner().invoke(_trial_command(), ["--run", str(run_id), "--scenario", "63", "--trial", "3"])

    assert result.exit_code == 0
    assert result.output.strip() == f"{run_id} 63 3"


def test_trial_options_read_the_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    run_id = uuid.uuid4()
    monkeypatch.setenv("ITBENCH_RUN_ID", str(run_id))
    monkeypatch.setenv("ITBENCH_SCENARIO", "63")
    monkeypatch.setenv("ITBENCH_TRIAL", "2")

    result = CliRunner().invoke(_trial_command(), [])

    assert result.exit_code == 0
    assert result.output.strip() == f"{run_id} 63 2"


def test_trial_options_prefer_the_option_over_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ITBENCH_TRIAL", "2")

    result = CliRunner().invoke(_trial_command(), ["--trial", "4"])

    assert result.output.strip().endswith(" 4")


def test_trial_options_reject_an_invalid_run() -> None:
    result = CliRunner().invoke(_trial_command(), ["--run", "not-a-uuid"])

    assert result.exit_code == 2
    assert "not a valid UUID" in result.output


def test_trial_options_reject_a_trial_below_one() -> None:
    result = CliRunner().invoke(_trial_command(), ["--trial", "0"])

    assert result.exit_code == 2


def test_trial_options_require_the_scenario_when_asked() -> None:
    result = CliRunner().invoke(_trial_command(scenario_required=True), [])

    assert result.exit_code == 2
    assert "--scenario" in result.output


def test_trial_options_accept_the_scenario_when_required() -> None:
    result = CliRunner().invoke(_trial_command(scenario_required=True), ["--scenario", "63"])

    assert result.exit_code == 0


def test_trial_options_keep_the_options_of_the_command() -> None:
    @click.command()
    @trial_options()
    @verbose_option
    @click.option("--name", default="x")
    def command(trial: ITBenchTrial, verbose: bool, name: str) -> None:
        click.echo(f"{trial.number} {verbose} {name}")

    result = CliRunner().invoke(command, ["--trial", "2", "-v", "--name", "y"])

    assert result.exit_code == 0
    assert result.output.strip() == "2 True y"
    assert {param.name for param in command.params} == {"run_id", "scenario_id", "trial_number", "verbose", "name"}


def test_trial_options_are_in_the_help() -> None:
    result = CliRunner().invoke(_trial_command(), ["--help"])

    assert "--run" in result.output
    assert "--scenario" in result.output
    assert "--trial" in result.output


def test_format_options_defaults() -> None:
    @click.command()
    @format_option
    def table(output_format: str) -> None:
        click.echo(output_format)

    @click.command()
    @detail_format_option
    def detail(output_format: str) -> None:
        click.echo(output_format)

    assert CliRunner().invoke(table, []).output.strip() == "table"
    assert CliRunner().invoke(detail, []).output.strip() == "text"
    assert CliRunner().invoke(table, ["--format", "json"]).output.strip() == "json"
    assert CliRunner().invoke(table, ["--format", "text"]).exit_code == 2
    assert CliRunner().invoke(detail, ["--format", "table"]).exit_code == 2


def test_kubeconfig_option_is_required_and_reads_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    @click.command()
    @kubeconfig_option
    def command(kubeconfig: str) -> None:
        click.echo(kubeconfig)

    assert CliRunner().invoke(command, []).exit_code == 2

    monkeypatch.setenv("KUBECONFIG", "/kube.conf")

    assert CliRunner().invoke(command, []).output.strip() == "/kube.conf"


def test_verbose_option_is_a_flag() -> None:
    @click.command()
    @verbose_option
    def command(verbose: bool) -> None:
        click.echo(str(verbose))

    assert CliRunner().invoke(command, []).output.strip() == "False"
    assert CliRunner().invoke(command, ["--verbose"]).output.strip() == "True"
    assert CliRunner().invoke(command, ["-v"]).output.strip() == "True"
