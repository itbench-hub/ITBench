"""Shared ``--usage`` support for the ``list`` commands."""

from collections.abc import Callable
from typing import Any

import click

from itbench.cli.render import Column, warn_skipped_scenario
from itbench.library.application import application_library
from itbench.library.fault import fault_library
from itbench.library.scenario import scenario_library
from itbench.library.waiter import waiter_collection
from itbench.statistics import ITBenchLibraryStatistics, ITBenchUsageSubject

USAGE_COLUMN = Column("scenarios", "Used in", style="dim", cell=lambda row: f"{len(row['scenarios'])} scenario(s)")


def usage_option[F: Callable[..., Any]](func: F) -> F:
    """Add a ``--usage`` flag that includes how many scenarios reference each entry."""
    return click.option(
        "--usage",
        "show_usage",
        is_flag=True,
        default=False,
        help="Include how many scenarios use each entry.",
    )(func)


def add_usage(rows: list[dict[str, Any]], key: str, subject: ITBenchUsageSubject) -> None:
    """Add ``uses`` and ``scenarios`` to each row, matching ``row[key]`` against scenario references."""
    statistics = ITBenchLibraryStatistics(
        fault_library,
        application_library,
        waiter_collection,
        scenario_library.scenarios(on_error=warn_skipped_scenario),
    )
    usage = statistics.usage(subject)
    for row in rows:
        entry = usage.get(row[key])
        row["uses"] = entry.uses if entry else 0
        row["scenarios"] = list(entry.scenarios) if entry else []
