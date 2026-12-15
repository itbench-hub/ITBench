"""Shared command line options for ITBench CLI commands.

Each decorator adds one option, or one group of options, with the same names, environment variables and help text in
every command. Output helpers live in :mod:`itbench.cli.render`.
"""

import functools
import uuid

from collections.abc import Callable
from typing import Any

import click

from itbench.paths import workspace
from itbench.run import DEFAULT_RUN_ID

OUTPUT_FORMATS = ("table", "json", "yaml")
DETAIL_FORMATS = ("text", "json", "yaml")


class UUIDParamType(click.ParamType):
    """A UUID, so that it is safe as a path part."""

    name = "uuid"

    def convert(self, value: Any, param: click.Parameter | None, ctx: click.Context | None) -> uuid.UUID:
        if isinstance(value, uuid.UUID):
            return value
        try:
            return uuid.UUID(str(value))
        except ValueError:
            self.fail(f"{value!r} is not a valid UUID.", param, ctx)


def detail_format_option[F: Callable[..., Any]](func: F) -> F:
    """Add a ``--format`` option for single-item commands (passed as ``output_format``)."""
    return click.option(
        "--format",
        "output_format",
        type=click.Choice(DETAIL_FORMATS),
        default="text",
        show_default=True,
        help="Output format.",
    )(func)


def format_option[F: Callable[..., Any]](func: F) -> F:
    """Add a ``--format`` option (passed to the command as ``output_format``)."""
    return click.option(
        "--format",
        "output_format",
        type=click.Choice(OUTPUT_FORMATS),
        default="table",
        show_default=True,
        help="Output format.",
    )(func)


def kubeconfig_option[F: Callable[..., Any]](func: F) -> F:
    """Add a required ``--kubeconfig`` option that falls back to ``$KUBECONFIG``."""
    return click.option(
        "--kubeconfig",
        required=True,
        envvar="KUBECONFIG",
        metavar="PATH",
        help="Path to kubeconfig file.",
    )(func)


def verbose_option[F: Callable[..., Any]](func: F) -> F:
    """Add a ``-v/--verbose`` flag that streams the Ansible output instead of showing a spinner."""
    return click.option(
        "-v",
        "--verbose",
        is_flag=True,
        default=False,
        help="Stream the Ansible output instead of showing a spinner.",
    )(func)


def trial_options(*, scenario_required: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Add ``--run``, ``--scenario`` and ``--trial``, and pass the command the trial they name as ``trial``.

    Each option falls back to the environment variable ``ITBENCH_RUN_ID``, ``ITBENCH_SCENARIO`` or ``ITBENCH_TRIAL``.
    Without a run, scenario and trial the command works on trial 1 of the default run. *scenario_required* is for
    commands that act on a scenario of the library, such as ``itbench inject faults``.
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @click.option(
            "--run",
            "run_id",
            type=UUIDParamType(),
            envvar="ITBENCH_RUN_ID",
            metavar="UUID",
            help="Run the trial belongs to. Defaults to the nil UUID.",
        )
        @click.option(
            "--scenario",
            "scenario_id",
            type=click.INT,
            required=scenario_required,
            envvar="ITBENCH_SCENARIO",
            metavar="ID",
            help="Scenario of the run.",
        )
        @click.option(
            "--trial",
            "trial_number",
            type=click.IntRange(min=1),
            default=1,
            envvar="ITBENCH_TRIAL",
            metavar="N",
            help="Trial number.",
            show_default=True,
        )
        @functools.wraps(func)
        def wrapper(
            *args: Any, run_id: uuid.UUID | None, scenario_id: int | None, trial_number: int, **kwargs: Any
        ) -> Any:
            trial = workspace.run(run_id or DEFAULT_RUN_ID, scenario_id).trial(trial_number)
            return func(*args, trial=trial, **kwargs)

        return wrapper

    return decorator
