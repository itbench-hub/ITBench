"""Tests that run the real kops binary against a local state store. No AWS is involved.

The unit tests have to assume what kOps prints. These check the assumptions this tool depends on, so a kOps upgrade
that changes them fails here instead of in the middle of a run. Run them with: mise run test:integration:cli (from clusters/kops)
"""

import shutil

from pathlib import Path

import pytest

from itbench_kops.kops_client import KOps

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("kops") is None, reason="kops is not on PATH: run through mise"),
]


def test_an_empty_state_store_has_no_clusters(tmp_path: Path) -> None:
    """kOps reports an empty state store as a failure (`no clusters found`, exit 1). list_clusters relies on it."""
    state_store = tmp_path / "state"
    state_store.mkdir()

    assert KOps(state_store.as_uri(), tmp_path / "kubeconfigs").list_clusters() == set()
