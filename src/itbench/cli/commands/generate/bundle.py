"""Generate bundle command for ITBench."""

import json

from pathlib import Path

import click

from kubernetes.client.exceptions import ApiException  # type: ignore[import-untyped]
from rich.markup import escape

from itbench.cli.commands.generate.kubeconfig import (
    DEFAULT_DURATION_MINUTES,
    MAX_DURATION_MINUTES,
    MIN_DURATION_MINUTES,
    MISSIONS,
    write_private_file,
)
from itbench.cli.options import kubeconfig_option
from itbench.cli.render import console, err_console, fail
from itbench.utils.cluster import ITBenchEnvironmentCluster

BUNDLE_FILE = "bundle.json"


@click.command(name="bundle", help="Generate the MCP endpoints and agent kubeconfigs for the agent runner.")
@click.option(
    "--duration",
    type=click.IntRange(MIN_DURATION_MINUTES, MAX_DURATION_MINUTES),
    default=DEFAULT_DURATION_MINUTES,
    metavar="MINUTES",
    help=f"Token lifetime in minutes ({MIN_DURATION_MINUTES}-{MAX_DURATION_MINUTES}). Defaults to {DEFAULT_DURATION_MINUTES}.",
)
@click.option(
    "--output",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    metavar="DIRECTORY",
    help=f"Directory to write {BUNDLE_FILE} to. Defaults to printing the bundle on stdout.",
)
@kubeconfig_option
def generate_bundle_command(duration: int, output: Path | None, kubeconfig: str) -> None:
    """Generate the bundle an agent runner needs: MCP endpoints, authentication and kubeconfigs.

    Reads the MCP server addresses, the CA certificate and the bearer token that `deploy environment`
    stored in the cluster, and issues a short-lived kubeconfig for each agent that was deployed. A server
    that is not installed, or an agent that was not deployed, is null. The bundle holds credentials, so
    it is written readable by you only. The tokens cannot be revoked, they stop working when they expire.

    Examples:

    \b
        itbench generate bundle --kubeconfig ~/.kube/config > bundle.json
        itbench generate bundle --duration 30 --output ./agent --kubeconfig ~/.kube/config
    """
    with console.status("Generating bundle…"):
        cluster = ITBenchEnvironmentCluster(kubeconfig)
        try:
            endpoints = cluster.read_agent_endpoints()
        except RuntimeError as exc:
            fail(f"[red]Bundle generation failed:[/red] {escape(str(exc))}")
        except ApiException as exc:
            fail(f"[red]Bundle generation failed:[/red] {escape(str(exc.reason))}")

        kubeconfigs: dict[str, dict | None] = {}
        for mission in MISSIONS:
            try:
                access = cluster.create_agent_access(mission=mission, minutes=duration)
                kubeconfigs[mission] = access.kubeconfig
            except RuntimeError as exc:
                kubeconfigs[mission] = None
                err_console.print(f"[yellow]No {mission} agent:[/yellow] {escape(str(exc))}")
            except ApiException as exc:
                fail(f"[red]Bundle generation failed:[/red] {escape(str(exc.reason))}")

    content = json.dumps(
        {
            "mcp_servers": endpoints.mcp_servers,
            "headers": {"Authorization": f"Bearer {endpoints.token}"},
            "ca_certificate": endpoints.ca_certificate,
            "kubeconfigs": kubeconfigs,
        },
        indent=2,
    )
    if output is None:
        click.echo(content)
        report = err_console
    else:
        output.mkdir(parents=True, exist_ok=True)
        destination = output / BUNDLE_FILE
        write_private_file(destination, content + "\n")
        report = console
        report.print(f"[bold green]Bundle written to {escape(str(destination))}.[/bold green]", soft_wrap=True)

    report.print(f"[dim]Tokens expire in {duration} minutes.[/dim]")
