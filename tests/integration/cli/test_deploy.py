"""Integration tests for the ITBench CLI deployment and management commands against a live cluster."""

import json
import subprocess

import pytest

from click.testing import CliRunner

from itbench.ansible import runner
from itbench.bundle import ITBenchAgentBundle
from itbench.cli.commands.generate.bundle import generate_bundle_command
from itbench.run import ITBenchRun

pytestmark = pytest.mark.integration


def test_cli_lifecycle_tools_and_bundle(itbench_cli: CliRunner, kubeconfig: str) -> None:
    """Test full CLI lifecycle: deploy agents, generate the agent bundle, and undeploy."""
    deploy = subprocess.run(
        ["uv", "run", "itbench", "deploy", "environment", "--only", "agents", "--kubeconfig", kubeconfig],
        capture_output=True,
        text=True,
        check=False,
    )
    assert deploy.returncode == 0, f"itbench deploy failed: {deploy.stderr}\n{deploy.stdout}"

    try:
        result = itbench_cli.invoke(generate_bundle_command, ["--kubeconfig", kubeconfig], catch_exceptions=False)
        assert result.exit_code == 0, result.output

        bundle = json.loads(ITBenchAgentBundle(runner.trial_workspace(ITBenchRun().trial())).path.read_text("utf-8"))
        # The remediation agent is off by default (`agents_remediation_enabled: false`) and the CLI has no
        # flag to enable it, so only the diagnosis agent exists after a default deploy.
        assert bundle["kubeconfigs"]["remediation"] is None
        content = bundle["kubeconfigs"]["diagnosis"]
        assert len(content["clusters"]) == 1
        assert len(content["users"]) == 1
        assert len(content["contexts"]) == 1
        assert "token" in content["users"][0]["user"]
        assert bundle["mcp_certificate"]
    finally:
        undeploy = subprocess.run(
            ["uv", "run", "itbench", "undeploy", "environment", "--yes", "--kubeconfig", kubeconfig],
            capture_output=True,
            text=True,
            check=False,
        )
        assert undeploy.returncode == 0, f"itbench undeploy failed: {undeploy.stderr}\n{undeploy.stdout}"
