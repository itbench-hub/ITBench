"""Tests for itbench.bundle."""

import base64
import json
import stat

from pathlib import Path

import pytest
import yaml

from itbench.bundle import ITBenchAgentBundle, ITBenchAgentBundleError
from itbench.workspace import ITBenchTrialWorkspace

MCP = {
    "mcp": {
        "certificateAuthority": {"certificate": "-----BEGIN CERTIFICATE-----"},
        "servers": {
            "jaeger": {"enabled": True, "endpoint": "https://10.0.0.1:8443/mcp/jaeger"},
            "opencost": {"enabled": False, "endpoint": "https://10.0.0.1:8443/mcp/opencost"},
            "prometheus": {"enabled": True, "endpoint": "https://10.0.0.1:8443/mcp/prometheus"},
        },
    }
}


@pytest.fixture
def trial_workspace(tmp_path: Path) -> ITBenchTrialWorkspace:
    workspace = ITBenchTrialWorkspace(tmp_path / "trial")
    workspace.ensure()
    (workspace.artifacts_directory / "mcp.json").write_text(json.dumps(MCP), encoding="utf-8")
    return workspace


@pytest.fixture
def kubeconfig(tmp_path: Path) -> Path:
    path = tmp_path / "kubeconfig"
    path.write_text(
        yaml.safe_dump(
            {
                "apiVersion": "v1",
                "kind": "Config",
                "current-context": "admin@kind",
                "clusters": [
                    {"name": "other", "cluster": {"server": "https://other:6443"}},
                    {
                        "name": "kind",
                        "cluster": {"server": "https://127.0.0.1:6443", "certificate-authority-data": "Q0E="},
                    },
                ],
                "users": [{"name": "admin", "user": {"client-key-data": "secret"}}],  # pragma: allowlist secret
                "contexts": [{"name": "admin@kind", "context": {"cluster": "kind", "user": "admin"}}],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_building_a_bundle_does_not_touch_the_disk(tmp_path: Path) -> None:
    bundle = ITBenchAgentBundle(ITBenchTrialWorkspace(tmp_path / "trial"))

    assert bundle.path == tmp_path / "trial" / "artifacts" / "bundle.json"
    assert not (tmp_path / "trial").exists()


def test_the_bundle_holds_the_servers_the_certificate_and_a_kubeconfig_for_each_agent(
    trial_workspace: ITBenchTrialWorkspace, kubeconfig: Path
) -> None:
    (trial_workspace.artifacts_directory / "agent-diagnosis-token").write_text("diagnosis-token\n", encoding="utf-8")
    (trial_workspace.artifacts_directory / "agent-remediation-token").write_text("remediation-token", encoding="utf-8")

    path = ITBenchAgentBundle(trial_workspace).generate(kubeconfig)

    document = json.loads(path.read_text(encoding="utf-8"))
    assert path == trial_workspace.artifacts_directory / "bundle.json"
    assert document["mcp_servers"] == {
        "jaeger": "https://10.0.0.1:8443/mcp/jaeger",
        "opencost": None,
        "prometheus": "https://10.0.0.1:8443/mcp/prometheus",
    }
    assert document["mcp_certificate"] == "-----BEGIN CERTIFICATE-----"
    assert set(document) == {"mcp_servers", "mcp_certificate", "kubeconfigs"}
    diagnosis = document["kubeconfigs"]["diagnosis"]
    assert diagnosis["clusters"] == [
        {"name": "itbench", "cluster": {"server": "https://127.0.0.1:6443", "certificate-authority-data": "Q0E="}}
    ]
    assert diagnosis["users"] == [{"name": "itbench-diagnosis", "user": {"token": "diagnosis-token"}}]
    assert diagnosis["current-context"] == "itbench-diagnosis"
    assert document["kubeconfigs"]["remediation"]["users"][0]["user"] == {"token": "remediation-token"}
    assert "secret" not in path.read_text(encoding="utf-8")


def test_an_agent_without_a_token_is_null(trial_workspace: ITBenchTrialWorkspace, kubeconfig: Path) -> None:
    (trial_workspace.artifacts_directory / "agent-diagnosis-token").write_text("diagnosis-token", encoding="utf-8")

    path = ITBenchAgentBundle(trial_workspace).generate(kubeconfig)

    kubeconfigs = json.loads(path.read_text(encoding="utf-8"))["kubeconfigs"]
    assert kubeconfigs["diagnosis"] is not None
    assert kubeconfigs["remediation"] is None


def test_the_bundle_is_readable_by_its_owner_only(trial_workspace: ITBenchTrialWorkspace, kubeconfig: Path) -> None:
    path = ITBenchAgentBundle(trial_workspace).generate(kubeconfig)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_certificate_authority_file_is_inlined(tmp_path: Path, trial_workspace: ITBenchTrialWorkspace) -> None:
    (tmp_path / "ca.crt").write_bytes(b"CA")
    (trial_workspace.artifacts_directory / "agent-diagnosis-token").write_text("t", encoding="utf-8")
    path = tmp_path / "config"
    path.write_text(
        yaml.safe_dump(
            {
                "current-context": "c",
                "clusters": [{"name": "k", "cluster": {"server": "https://s", "certificate-authority": "ca.crt"}}],
                "contexts": [{"name": "c", "context": {"cluster": "k", "user": "u"}}],
            }
        ),
        encoding="utf-8",
    )

    bundle = ITBenchAgentBundle(trial_workspace).generate(path)

    cluster = json.loads(bundle.read_text(encoding="utf-8"))["kubeconfigs"]["diagnosis"]["clusters"][0]["cluster"]
    assert cluster == {"server": "https://s", "certificate-authority-data": base64.b64encode(b"CA").decode()}


def test_a_missing_mcp_file_asks_for_a_deployment(tmp_path: Path, kubeconfig: Path) -> None:
    workspace = ITBenchTrialWorkspace(tmp_path / "trial")
    workspace.ensure()

    assert issubclass(ITBenchAgentBundleError, RuntimeError)

    with pytest.raises(ITBenchAgentBundleError, match="deploy environment"):
        ITBenchAgentBundle(workspace).generate(kubeconfig)


def test_a_kubeconfig_without_a_current_context_is_rejected(
    tmp_path: Path, trial_workspace: ITBenchTrialWorkspace
) -> None:
    path = tmp_path / "config"
    path.write_text(yaml.safe_dump({"clusters": [], "contexts": []}), encoding="utf-8")

    with pytest.raises(ITBenchAgentBundleError, match="no current context"):
        ITBenchAgentBundle(trial_workspace).generate(path)
