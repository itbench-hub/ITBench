"""Tests for the command line: the command tree, the settings read from the environment and the exit codes."""

from collections.abc import Callable
from unittest.mock import patch

import pytest

from click.testing import CliRunner

from itbench_kops.cli.main import cli
from itbench_kops.deployment import Deployment
from itbench_kops.errors import ConfigError
from itbench_kops.runner import Runner

ENVIRON = {"ITBENCH_CLUSTER_BUCKET": "itbench-dev"}


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _recording(received: list[Deployment]) -> Callable[[Runner], int]:
    """An action for `Runner.<verb>` that notes the deployment it ran for and succeeds."""

    def action(self: Runner) -> int:
        received.append(self.deployment)
        return 0

    return action


@pytest.mark.parametrize("verb", ["create", "delete", "export"])
@pytest.mark.parametrize(
    ("target", "clusters"),
    [("environment", 1), ("orchestrator", 1), ("stack", 5)],
)
def test_every_command_runs_its_action_on_the_right_clusters(
    runner: CliRunner, verb: str, target: str, clusters: int
) -> None:
    received: list[Deployment] = []

    with patch.object(Runner, verb, autospec=True, side_effect=_recording(received)):
        result = runner.invoke(cli, [verb, target], env=ENVIRON)

    assert result.exit_code == 0
    assert len(received[0].cluster_specs()) == clusters


def test_the_exit_status_of_the_action_is_returned(runner: CliRunner) -> None:
    with patch.object(Runner, "create", autospec=True, return_value=1):
        result = runner.invoke(cli, ["create", "stack"], env=ENVIRON)

    assert result.exit_code == 1


def test_an_expected_failure_is_reported_without_a_traceback(runner: CliRunner) -> None:
    with patch.object(Runner, "create", autospec=True, side_effect=ConfigError("bad setting")):
        result = runner.invoke(cli, ["create", "stack"], env=ENVIRON)

    assert result.exit_code == 1
    assert "Error: bad setting" in result.output
    assert "Traceback" not in result.output


def test_a_missing_bucket_is_reported(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["create", "stack"])

    assert result.exit_code == 1
    assert "ITBENCH_CLUSTER_BUCKET is not set" in result.output


def test_the_environment_variables_configure_the_stack(runner: CliRunner) -> None:
    received: list[Deployment] = []

    environ = {**ENVIRON, "ITBENCH_CLUSTER_ENVIRONMENTS": "2", "ITBENCH_CLUSTER_NAME_PREFIX": "demo"}
    with patch.object(Runner, "create", autospec=True, side_effect=_recording(received)):
        runner.invoke(cli, ["create", "stack"], env=environ)

    assert [spec.name for spec in received[0].cluster_specs()] == [
        "demo-stack-orchestrator-aws.k8s.local",
        "demo-stack-environment-1-aws.k8s.local",
        "demo-stack-environment-2-aws.k8s.local",
    ]


@pytest.mark.parametrize(
    "argv",
    [["create", "cluster"], ["destroy", "stack"], ["list", "stack"], ["stack", "create"]],
)
def test_unknown_commands_are_rejected(runner: CliRunner, argv: list[str]) -> None:
    result = runner.invoke(cli, argv, env=ENVIRON)

    assert result.exit_code == 2


def test_help_lists_the_verbs_and_the_settings(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["--help"])

    assert result.exit_code == 0
    for word in ("create", "delete", "export", "ITBENCH_CLUSTER_BUCKET", "ITBENCH_CLUSTER_ENVIRONMENTS", "AWS_REGION"):
        assert word in result.output


@pytest.mark.parametrize("verb", ["create", "delete", "export"])
def test_every_verb_offers_the_three_targets(runner: CliRunner, verb: str) -> None:
    result = runner.invoke(cli, [verb, "--help"])

    assert result.exit_code == 0
    for target in ("environment", "orchestrator", "stack"):
        assert target in result.output
