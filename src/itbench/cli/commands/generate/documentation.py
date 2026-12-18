"""CLI command to generate Markdown documentation for ITBench primitives."""

import click

from itbench.cli.render import report_written
from itbench.documentation import documentation


@click.command(name="documentation", help="Generate Markdown documentation for ITBench library primitives.")
def generate_documentation_command() -> None:
    """Generate Markdown documentation for all benchmark primitives into the repository's ``documentation/library``."""
    for subject, path in documentation.generate():
        report_written(subject, path)
