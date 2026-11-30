"""Tests for the logging setup: the cluster prefix and the handler."""

import logging

import pytest

from rich.logging import RichHandler

from itbench_kops.log import LOGGER_NAME, ClusterLogger, configure_logging


def test_messages_are_prefixed_with_the_cluster(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        ClusterLogger("demo-aws.k8s.local").info("valid")

    assert caplog.messages == ["[demo-aws.k8s.local] valid"]


def test_message_arguments_are_formatted(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        ClusterLogger("c").info("waiting %ds", 5)

    assert caplog.messages == ["[c] waiting 5s"]


def test_configuring_twice_keeps_one_rich_handler() -> None:
    logger = logging.getLogger(LOGGER_NAME)
    saved = list(logger.handlers)
    try:
        configure_logging()
        configure_logging()

        assert [type(handler) for handler in logger.handlers] == [RichHandler]
    finally:
        logger.handlers[:] = saved
