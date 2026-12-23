"""Explain fault sub-command for ITBench."""

import re

from typing import Any

import click

from rich.markup import escape
from rich.panel import Panel

from itbench.cli.options import detail_format_option
from itbench.cli.render import console, emit_structured, exit_not_found, print_yaml
from itbench.library.fault import fault_library
from itbench.models.entries.fault import ITBenchLibraryFaultEntry
from itbench.models.kubernetes import KUBERNETES_OBJECT_CLASSES


def _placeholder_name(class_name: str) -> str:
    """Derive a YAML placeholder name from a KubernetesObject class name.

    E.g. ``KubernetesWorkload`` -> ``<workload-name>``,
         ``KubernetesService``  -> ``<service-name>``.
    """
    suffix = class_name.removeprefix("Kubernetes")
    kebab = re.sub(r"(?<!^)(?=[A-Z])", "-", suffix).lower()
    return f"<{kebab}-name>"


def _target_example(class_name: str) -> dict[str, Any] | None:
    """Build an example ``kubernetes`` target for a KubernetesObject class name."""
    cls = KUBERNETES_OBJECT_CLASSES.get(class_name)
    if cls is None:
        return None

    fields = cls.model_fields
    target: dict[str, Any] = {
        "apiVersion": fields["api_version"].default,
        "kind": fields["kind"].default,
        "name": _placeholder_name(class_name),
    }
    namespace = fields.get("namespace")
    if namespace is not None and namespace.annotation is not type(None):
        target["namespace"] = "<namespace>"
    return {"kubernetes": target}


def _render_status(fault: ITBenchLibraryFaultEntry) -> None:
    if fault.status is None:
        return

    console.print("[bold]STATUS[/bold]")
    retired = fault.status.retired
    if retired is not None:
        reason = f": {escape(retired.reason)}" if retired.reason else ""
        console.print(f"  Retired in {escape(retired.version)}{reason}")
    converted = fault.status.converted
    if converted is not None:
        console.print(
            f"  Converted to waiter [cyan]{escape(converted.id)}[/cyan] in {escape(converted.version)} "
            f"[dim](run `itbench explain waiter {escape(converted.id)}`)[/dim]",
            soft_wrap=True,
        )
    console.print()


def _render_fault(slug: str, fault: ITBenchLibraryFaultEntry) -> None:
    """Render a fault as a Rich man-page."""
    console.print()
    console.print(
        Panel(
            f"[bold]{escape(fault.name)}[/bold]\n\n"
            f"[dim]slug:[/dim] {escape(slug)}   "
            f"[dim]platform:[/dim] {escape(fault.platform)}   "
            f"[dim]tags:[/dim] {escape(', '.join(fault.tags))}",
            title="[bold blue]FAULT[/bold blue]",
            border_style="blue",
        )
    )

    _render_status(fault)

    console.print("[bold]DESCRIPTION[/bold]")
    console.print(f"  {escape(fault.description)}\n")

    console.print("[bold]EXPECTATION[/bold]")
    console.print(f"  {escape(fault.expectation)}\n")

    if fault.alert_names:
        console.print("[bold]ALERTS[/bold]")
        console.print(f"  {escape(', '.join(fault.alert_names))}\n")

    if fault.signals.kubernetes.policy_reports:
        console.print("[bold]POLICY REPORTS[/bold]")
        for report in fault.signals.kubernetes.policy_reports:
            console.print(f"  {escape(report.policy)}: {'absent' if report.absent else escape(str(report.status))}")
        console.print()

    if fault.targets:
        console.print("[bold]TARGETS[/bold] [dim](in the order of the scenario's targets)[/dim]")
        for position, target in enumerate(fault.targets, 1):
            console.print(f"  {position}. kubernetes: {escape(target.kubernetes)}")
        console.print()

    targets = [example for target in fault.targets if (example := _target_example(target.kubernetes)) is not None]
    example = {"faults": [{"injections": [{"id": slug, "targets": targets}]}]}
    console.print("[bold]SCENARIO YAML EXAMPLE[/bold]")
    console.print("  # In library/scenarios/<id>/scenario.yaml", markup=False)
    print_yaml(example)
    console.print()

    if fault.resources:
        console.print("[bold]RESOURCES[/bold]")
        for url in fault.resources:
            console.print(f"  {escape(url)}")
        console.print()


@click.command(name="fault", help="Explain a fault by its slug.")
@click.argument("slug")
@detail_format_option
def explain_fault(slug: str, output_format: str) -> None:
    """Print a formatted man-page for a fault."""
    fault = fault_library.get(slug)
    if fault is None:
        exit_not_found("Fault", slug, fault_library, "itbench list faults")

    if output_format != "text":
        emit_structured(fault.model_dump(mode="json"), output_format)
        return

    _render_fault(slug, fault)
