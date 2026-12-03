"""Filesystem locations used by itbench-kops, worked out when they are needed rather than at import time."""

from pathlib import Path


def kops_directory() -> Path:
    """The `clusters/kops` directory of the checkout. The tool runs from it, through `uv run` in the mise tasks."""
    return Path(__file__).resolve().parents[2]


def repository_directory() -> Path:
    """The root of the checkout, where the `itbench` CLI project lives."""
    return kops_directory().parents[1]


def kubeconfig_directory() -> Path:
    """Where exported kubeconfigs are written."""
    return kops_directory() / "kubeconfigs"
