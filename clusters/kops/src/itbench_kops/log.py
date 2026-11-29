"""Logging for itbench-kops: one Rich handler, and a logger that prefixes each line with its cluster name."""

import logging

from collections.abc import MutableMapping
from typing import Any

from rich.console import Console
from rich.logging import RichHandler

LOGGER_NAME = "itbench_kops"


class ClusterLogger(logging.LoggerAdapter[logging.Logger]):
    """Prefix every message with the name of the cluster it is about, so parallel output stays readable."""

    def __init__(self, cluster: str) -> None:
        super().__init__(logging.getLogger(f"{LOGGER_NAME}.cluster"))
        self.cluster = cluster

    def process(self, msg: Any, kwargs: MutableMapping[str, Any]) -> tuple[Any, MutableMapping[str, Any]]:
        return f"[{self.cluster}] {msg}", kwargs


def configure_logging(level: int = logging.INFO) -> None:
    """Send the tool's log records to stderr through a Rich handler. Safe to call more than once."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.handlers.clear()
    logger.addHandler(RichHandler(console=Console(stderr=True), omit_repeated_times=False, show_path=False))
    logger.setLevel(level)
