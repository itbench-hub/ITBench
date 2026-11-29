"""The body every command shares: read the settings, run the action and turn failures into exit codes."""

import os

from collections.abc import Callable

import click

from itbench_kops.deployment import Deployment, Target
from itbench_kops.errors import CLIError
from itbench_kops.log import configure_logging
from itbench_kops.runner import Runner


def execute(action: Callable[[Runner], int], target: Target) -> None:
    """Run the action on the clusters of the target. A failure the tool expects is reported without a traceback."""
    configure_logging()
    try:
        status = action(Runner(Deployment.from_environment(target, os.environ)))
    except CLIError as error:
        raise click.ClickException(str(error)) from error
    if status:
        raise SystemExit(status)
