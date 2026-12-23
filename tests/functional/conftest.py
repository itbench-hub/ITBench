"""Shared fixtures and markers for ITBench functional tests.

A functional test runs what the CLI runs, with the real ``ansible_runner`` and the real playbooks of ``project/``, and
checks what it leaves behind: the files of the trial directory. They are marked with ``@pytest.mark.functional``, take
seconds each, and are **skipped** unless ``--functional`` is passed, so the normal unit-test run stays fast. A test that
needs a cluster also takes the ``kubeconfig`` fixture, which skips it when ``KUBECONFIG`` is unset.

Prerequisites (handled by the CI workflow or the developer): ``mise run install:dependencies:dev``, which installs the
Ansible collections that ``ansible.cfg`` and the playbooks use.
"""

import os

from collections.abc import Iterator
from pathlib import Path

import pytest

from itbench.run import ITBenchRun, ITBenchTrial
from itbench.workspace import workspace


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "functional: marks tests as functional tests (run the CLI and the playbooks, and check what they leave)",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip functional tests unless the --functional flag is passed."""
    if config.getoption("--functional", default=False):
        return
    skip_marker = pytest.mark.skip(reason="pass --functional to run functional tests")
    for item in items:
        if item.get_closest_marker("functional"):
            item.add_marker(skip_marker)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--functional",
        action="store_true",
        default=False,
        help="Run functional tests, which launch Ansible.",
    )


@pytest.fixture(autouse=True)
def _isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep ``~/.itbench`` and the trial selection of the environment out of every test.

    ``ansible.cfg`` names ``~/.itbench/passwords/ansible-vault`` and Ansible stops when it is missing, so the password
    is created in the temporary home, the way ``itbench generate passwords ansible-vault`` creates it.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("ITBENCH_RUN_ID", "ITBENCH_SCENARIO", "ITBENCH_TRIAL"):
        monkeypatch.delenv(name, raising=False)
    workspace.passwords.create_ansible_vault()
    yield


@pytest.fixture
def trial() -> ITBenchTrial:
    """A trial of a new run, whose directory is below the temporary home."""
    return ITBenchRun.new(1).trial()


@pytest.fixture(scope="session")
def kubeconfig() -> str:
    """Return the kubeconfig path from the environment, skipping if absent."""
    path = os.environ.get("KUBECONFIG")
    if not path:
        pytest.skip("KUBECONFIG environment variable is not set")
    return path
