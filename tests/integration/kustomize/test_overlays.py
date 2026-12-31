"""Render the application overlays against their pinned upstream commits and check key properties.

These tests fetch from GitHub and run ``kustomize``, but need no cluster. The layout built here mirrors the one the
``applications`` role builds at deploy time.
"""

import re
import shutil
import subprocess
import sys

from pathlib import Path

import pytest
import yaml

from itbench.repository import repository

pytestmark = pytest.mark.integration

KUSTOMIZE_DIRECTORY = repository.ansible_project / "roles" / "applications" / "files" / "kustomize"
SANDBOX_TOLERATION = {"effect": "NoSchedule", "key": "itbench.io/sandbox", "operator": "Equal", "value": "true"}
WORKLOAD_KINDS = ("Deployment", "StatefulSet")
CREDENTIAL_NAMES = {"accounts-db-config", "ledger-db-config", "demo-data-config"}
READERS = {"contacts", "userservice"}


def _run(command: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(command, capture_output=True, check=False, cwd=cwd, text=True)
    if result.returncode != 0:
        pytest.fail(f"{' '.join(command)} exited with {result.returncode}:\n{result.stderr}")
    return result.stdout


def _checkout(pin_name: str, destination: Path) -> None:
    """Fetch only the pinned commit."""
    pin = yaml.safe_load((repository.group_vars / "all" / "github_tag.yaml").read_text())[pin_name]
    destination.mkdir()
    _run(["git", "init", "--quiet"], cwd=destination)
    _run(["git", "fetch", "--quiet", "--depth=1", pin["url"], pin["commit"]], cwd=destination)
    _run(["git", "checkout", "--quiet", "FETCH_HEAD"], cwd=destination)


def _kustomize_build(directory: Path) -> list[dict]:
    kustomize = shutil.which("kustomize")
    if kustomize is None:
        pytest.fail("kustomize is not on PATH; run the tests through mise")
    return [document for document in yaml.safe_load_all(_run([kustomize, "build", str(directory)])) if document]


def _workloads(documents: list[dict]) -> list[dict]:
    return [document for document in documents if document["kind"] in WORKLOAD_KINDS]


def _names(documents: list[dict], kind: str) -> set[str]:
    return {document["metadata"]["name"] for document in documents if document["kind"] == kind}


@pytest.fixture(scope="module")
def bank_of_anthos(tmp_path_factory: pytest.TempPathFactory) -> list[dict]:
    root = tmp_path_factory.mktemp("bank-of-anthos")
    _checkout("github_tag_bank_of_anthos", root / "upstream")
    _run(
        [
            sys.executable,
            str(KUSTOMIZE_DIRECTORY / "bank_of_anthos" / "build_base.py"),
            str(root / "upstream" / "kubernetes-manifests"),
            str(root / "base"),
        ]
    )
    shutil.copytree(KUSTOMIZE_DIRECTORY / "bank_of_anthos" / "overlay", root / "overlay")
    return _kustomize_build(root / "overlay")


@pytest.fixture(scope="module")
def microservices_demo(tmp_path_factory: pytest.TempPathFactory) -> list[dict]:
    root = tmp_path_factory.mktemp("microservices-demo")
    _checkout("github_tag_microservices_demo", root / "upstream")
    shutil.copytree(KUSTOMIZE_DIRECTORY / "microservices_demo" / "overlay", root / "overlay")
    return _kustomize_build(root / "overlay")


@pytest.fixture(scope="module")
def pod_info(tmp_path_factory: pytest.TempPathFactory) -> list[dict]:
    root = tmp_path_factory.mktemp("pod-info")
    _checkout("github_tag_pod_info", root / "upstream")
    upstream_kustomization = root / "upstream" / "deploy" / "microservices" / "kustomization.yaml"
    doc = yaml.safe_load(upstream_kustomization.read_text(encoding="utf-8"))
    doc.pop("namespace", None)
    if "resources" in doc and isinstance(doc["resources"], list):
        doc["resources"] = [r for r in doc["resources"] if r != "namespace.yaml"]
    upstream_kustomization.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    shutil.copytree(KUSTOMIZE_DIRECTORY / "pod_info" / "overlay", root / "overlay")
    return _kustomize_build(root / "overlay")


def test_bank_of_anthos_credentials_are_secrets_not_config_maps(bank_of_anthos: list[dict]) -> None:
    assert not CREDENTIAL_NAMES & _names(bank_of_anthos, "ConfigMap")
    assert _names(bank_of_anthos, "Secret") >= CREDENTIAL_NAMES


def test_bank_of_anthos_nothing_still_references_the_removed_config_maps(bank_of_anthos: list[dict]) -> None:
    referencing = [
        workload["metadata"]["name"]
        for workload in _workloads(bank_of_anthos)
        for container in workload["spec"]["template"]["spec"]["containers"]
        for source in container.get("envFrom", [])
        if source.get("configMapRef", {}).get("name") in CREDENTIAL_NAMES
    ]
    assert referencing == []


def test_bank_of_anthos_workloads_use_the_service_account_and_tolerate_sandbox_nodes(
    bank_of_anthos: list[dict],
) -> None:
    workloads = _workloads(bank_of_anthos)
    assert workloads
    wrong = [
        workload["metadata"]["name"]
        for workload in workloads
        if workload["spec"]["template"]["spec"].get("serviceAccountName") != "bank-of-anthos"
        or SANDBOX_TOLERATION not in workload["spec"]["template"]["spec"].get("tolerations", [])
    ]
    assert wrong == []


def test_bank_of_anthos_python_and_java_services_are_instrumented(bank_of_anthos: list[dict]) -> None:
    instrumented = {
        workload["metadata"]["name"]
        for workload in _workloads(bank_of_anthos)
        if any(
            key.startswith("instrumentation.opentelemetry.io/inject-")
            for key in workload["spec"]["template"]["metadata"].get("annotations", {})
        )
    }
    assert instrumented == {
        "contacts",
        "frontend",
        "userservice",
        "balancereader",
        "ledgerwriter",
        "transactionhistory",
    }


def test_microservices_demo_has_no_external_frontend_service(microservices_demo: list[dict]) -> None:
    assert "frontend-external" not in _names(microservices_demo, "Service")
    assert "frontend" in _names(microservices_demo, "Service")


def test_microservices_demo_workloads_use_the_default_seccomp_profile_and_tolerate_sandbox_nodes(
    microservices_demo: list[dict],
) -> None:
    workloads = _workloads(microservices_demo)
    assert len(workloads) == 12
    wrong = [
        workload["metadata"]["name"]
        for workload in workloads
        if workload["spec"]["template"]["spec"]["securityContext"].get("seccompProfile") != {"type": "RuntimeDefault"}
        or SANDBOX_TOLERATION not in workload["spec"]["template"]["spec"].get("tolerations", [])
    ]
    assert wrong == []


def test_microservices_demo_redis_is_pinned_by_digest(microservices_demo: list[dict]) -> None:
    redis = next(
        workload for workload in _workloads(microservices_demo) if workload["metadata"]["name"] == "redis-cart"
    )
    images = [container["image"] for container in redis["spec"]["template"]["spec"]["containers"]]
    assert images
    assert all(re.fullmatch(r"redis(:alpine)?@sha256:[0-9a-f]{64}", image) for image in images), images


def test_bank_of_anthos_accounts_db_uri_is_built_from_the_secret_credentials(bank_of_anthos: list[dict]) -> None:
    """$(VAR) expands only for variables defined earlier in the same env list, so the order matters."""
    secrets = [document for document in bank_of_anthos if document["kind"] == "Secret"]
    assert not any("ACCOUNTS_DB_URI" in (secret.get("data") or {}) for secret in secrets)

    readers = [workload for workload in _workloads(bank_of_anthos) if workload["metadata"]["name"] in READERS]
    assert {workload["metadata"]["name"] for workload in readers} == READERS
    for workload in readers:
        (container,) = workload["spec"]["template"]["spec"]["containers"]
        names = [variable["name"] for variable in container["env"]]
        assert names.count("ACCOUNTS_DB_URI") == 1, workload["metadata"]["name"]
        assert names.index("POSTGRES_USER") < names.index("ACCOUNTS_DB_URI"), workload["metadata"]["name"]
        assert names.index("POSTGRES_PASSWORD") < names.index("ACCOUNTS_DB_URI"), workload["metadata"]["name"]
        uri = next(variable for variable in container["env"] if variable["name"] == "ACCOUNTS_DB_URI")
        assert uri["value"] == "postgresql://$(POSTGRES_USER):$(POSTGRES_PASSWORD)@accounts-db:5432/accounts-db"


def test_pod_info_workloads_tolerate_sandbox_nodes(pod_info: list[dict]) -> None:
    workloads = _workloads(pod_info)
    assert len(workloads) == 10
    wrong = [
        workload["metadata"]["name"]
        for workload in workloads
        if SANDBOX_TOLERATION not in workload["spec"]["template"]["spec"].get("tolerations", [])
    ]
    assert wrong == []


def test_pod_info_services_export_telemetry_to_the_collector(pod_info: list[dict]) -> None:
    exporting = {
        workload["metadata"]["name"]
        for workload in _workloads(pod_info)
        if any(
            variable["name"] == "OTEL_EXPORTER_OTLP_ENDPOINT" and variable["value"] == "http://podinfo-collector:4318"
            for container in workload["spec"]["template"]["spec"]["containers"]
            for variable in container.get("env", [])
        )
    }
    assert exporting == {"climate", "forecast", "nowcast", "radar", "satellite", "station", "weather"}


def test_pod_info_has_horizontal_pod_autoscalers(pod_info: list[dict]) -> None:
    hpas = _names(pod_info, "HorizontalPodAutoscaler")
    assert hpas == {"climate", "forecast", "nowcast", "radar", "satellite", "station", "weather"}
