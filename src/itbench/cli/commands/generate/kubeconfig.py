"""Generate kubeconfig command for ITBench."""

import os

from pathlib import Path

import click
import yaml

from kubernetes.client.exceptions import ApiException  # type: ignore[import-untyped]
from rich.markup import escape

from itbench.cli.options import kubeconfig_option
from itbench.cli.render import console, err_console, fail
from itbench.utils.cluster import ITBenchEnvironmentCluster

MISSIONS = ("diagnosis", "remediation")
DEFAULT_DURATION_MINUTES = 15
MIN_DURATION_MINUTES = 15
MAX_DURATION_MINUTES = 60


def write_private_file(path: Path, content: str) -> None:
    """Write *content* to *path* so that only the owner can read it, even when the file already existed."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(content)
    path.chmod(0o600)


@click.command(name="kubeconfig", help="Generate a short-lived, restricted kubeconfig for an AI agent.")
@click.option(
    "--mission",
    type=click.Choice(MISSIONS),
    required=True,
    help="Access level: diagnosis is read-only, remediation can also change the faulted objects.",
)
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
    help="Directory to write kubeconfig-<mission> to. Defaults to printing the kubeconfig on stdout.",
)
@kubeconfig_option
def generate_kubeconfig_command(mission: str, duration: int, output: Path | None, kubeconfig: str) -> None:
    """Generate a short-lived kubeconfig for the agent ServiceAccount of a mission.

    Talks to the live cluster in the current context of --kubeconfig. The agent can only act in the
    namespaces labelled itbench.io/inject=true. The token cannot be revoked, it stops working when
    it expires. The generated file holds a bearer token, so it is written readable by you only.

    Examples:

    \b
        itbench generate kubeconfig --mission diagnosis --kubeconfig ~/.kube/config > agent.kubeconfig
        itbench generate kubeconfig --mission remediation --duration 30 --kubeconfig ~/.kube/config
        itbench generate kubeconfig --mission remediation --output ./agent --kubeconfig ~/.kube/config
    """
    with console.status("Generating kubeconfig…"):
        try:
            cluster = ITBenchEnvironmentCluster(kubeconfig)
            access = cluster.create_agent_access(mission=mission, minutes=duration)
        except RuntimeError as exc:
            fail(f"[red]Kubeconfig generation failed:[/red] {escape(str(exc))}")
        except ApiException as exc:
            fail(f"[red]Kubeconfig generation failed:[/red] {escape(str(exc.reason))}")

    content = yaml.safe_dump(access.kubeconfig, sort_keys=False)
    if output is None:
        click.echo(content, nl=False)
        report = err_console
    else:
        output.mkdir(parents=True, exist_ok=True)
        destination = output / f"kubeconfig-{mission}"
        write_private_file(destination, content)
        report = console
        report.print(f"[bold green]Kubeconfig written to {escape(str(destination))}.[/bold green]", soft_wrap=True)

    report.print(f"[dim]Mission: {mission}. Expires: {access.expires.isoformat()}.[/dim]")
    report.print(f"[dim]Namespaces: {escape(', '.join(access.namespaces)) or 'none'}.[/dim]")
