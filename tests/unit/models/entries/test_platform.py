"""Tests for ITBenchPlatform enum."""

from itbench.models.entries.platform import ITBenchPlatform


def test_platform_values() -> None:
    assert ITBenchPlatform.Kubernetes == "Kubernetes"
    assert ITBenchPlatform.Localhost == "Localhost"
    assert ITBenchPlatform.OpenShift == "OpenShift"
