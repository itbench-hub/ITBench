"""Tests for the ServiceAccount token generator of the agents role (``generate_token.py``)."""

import importlib.util
import subprocess
import sys

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from kubernetes.client.exceptions import ApiException  # type: ignore[import-untyped]

from itbench.repository import repository

GENERATE_TOKEN = repository.ansible_project / "roles" / "agents" / "files" / "kubernetes" / "generate_token.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("generate_token", GENERATE_TOKEN)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _core_api(token: str = "secret-token") -> MagicMock:
    core_api = MagicMock()
    core_api.create_namespaced_service_account_token.return_value.status.token = token
    return core_api


def _generate(core_api: MagicMock, output: Path, minutes: int = 15) -> int:
    with (
        patch("kubernetes.config.new_client_from_config"),
        patch("kubernetes.client.CoreV1Api", return_value=core_api),
    ):
        return _load_script().main("agent-diagnosis", "itbench-agents", minutes, output)


def test_the_token_is_written_to_the_output_file_for_the_owner_only(tmp_path: Path) -> None:
    core_api = _core_api("secret-token")
    output = tmp_path / "agent-diagnosis-token"

    assert _generate(core_api, output) == 0

    assert output.read_text() == "secret-token"
    assert output.stat().st_mode & 0o777 == 0o600


def test_the_token_is_requested_for_the_service_account_and_the_lifetime(tmp_path: Path) -> None:
    core_api = _core_api()

    _generate(core_api, tmp_path / "token", minutes=30)

    name, namespace, request = core_api.create_namespaced_service_account_token.call_args.args
    assert (name, namespace) == ("agent-diagnosis", "itbench-agents")
    assert request.spec.expiration_seconds == 30 * 60


def test_the_token_is_not_printed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _generate(_core_api("secret-token"), tmp_path / "token")

    captured = capsys.readouterr()
    assert "secret-token" not in captured.out
    assert "secret-token" not in captured.err


def test_an_existing_file_is_replaced_and_made_private(tmp_path: Path) -> None:
    output = tmp_path / "token"
    output.write_text("old-token-with-a-longer-value")
    output.chmod(0o644)

    assert _generate(_core_api("new"), output) == 0

    assert output.read_text() == "new"
    assert output.stat().st_mode & 0o777 == 0o600


def test_the_kubeconfig_is_the_one_ansible_uses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("K8S_AUTH_KUBECONFIG", "/path/to/kubeconfig")

    with (
        patch("kubernetes.config.new_client_from_config") as mock_new_client,
        patch("kubernetes.client.CoreV1Api", return_value=_core_api()),
    ):
        _load_script().main("agent-diagnosis", "itbench-agents", 15, tmp_path / "token")

    mock_new_client.assert_called_once_with(config_file="/path/to/kubeconfig")


def test_the_default_kubeconfig_is_used_when_none_is_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("K8S_AUTH_KUBECONFIG", raising=False)

    with (
        patch("kubernetes.config.new_client_from_config") as mock_new_client,
        patch("kubernetes.client.CoreV1Api", return_value=_core_api()),
    ):
        _load_script().main("agent-diagnosis", "itbench-agents", 15, tmp_path / "token")

    mock_new_client.assert_called_once_with(config_file=None)


def test_a_rejected_request_fails_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    core_api = _core_api()
    core_api.create_namespaced_service_account_token.side_effect = ApiException(status=404, reason="Not Found")
    output = tmp_path / "token"

    assert _generate(core_api, output) == 1

    assert "ServiceAccount 'itbench-agents/agent-diagnosis': Not Found" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize(
    "arguments",
    [[], ["agent-diagnosis", "itbench-agents", "15"], ["agent-diagnosis", "itbench-agents", "soon", "token"]],
)
def test_wrong_arguments_print_the_usage_and_exit_with_2(arguments: list[str], tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(GENERATE_TOKEN), *arguments],
        capture_output=True,
        check=False,
        cwd=tmp_path,
        text=True,
    )

    assert result.returncode == 2
    assert "Usage: generate_token.py NAME NAMESPACE MINUTES OUTPUT_FILE" in result.stderr
