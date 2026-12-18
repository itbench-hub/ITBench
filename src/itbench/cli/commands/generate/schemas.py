"""CLI command to generate JSON schemas for ITBench."""

import click

from itbench.cli.render import report_written
from itbench.schema import schemas


@click.command(name="schemas", help="Compile and export the JSON schemas for the ITBench library files.")
def generate_schemas_command() -> None:
    """Compile and export JSON schemas for all ITBench library files into the repository's ``schemas/json``."""
    for subject, path in schemas.generate():
        report_written(subject, path)
