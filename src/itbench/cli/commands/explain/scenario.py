"""Explain scenario sub-command for ITBench."""

from typing import Any

import click

from rich import box
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from itbench.cli.options import ScenarioParamType, detail_format_option, load_scenario
from itbench.cli.render import console, emit_structured
from itbench.library.scenario import ITBenchScenario
from itbench.models.entries import scenario as scenario_entry
from itbench.models.entries.waiter import ITBenchWaiter


def _target_label(target: scenario_entry.FaultTarget) -> str:
    """Format a Kubernetes injection target as ``Kind name (namespace)``."""
    obj = target.kubernetes
    label = f"{obj.kind} {obj.name}"
    if obj.namespace:
        label += f" ({obj.namespace})"
    return label


def _injection_cell(fault: scenario_entry.Fault) -> str:
    """Format a fault block's injections, each followed by its targets."""
    lines: list[str] = []
    for injection in fault.injections:
        lines.append(f"[cyan]{escape(injection.id)}[/cyan]")
        lines.extend(f"  → {escape(_target_label(target))}" for target in injection.targets)
    return "\n".join(lines)


def _waiter_cell(waiters: list[ITBenchWaiter]) -> str:
    """Format a list of waiters as one id per line."""
    return "\n".join(escape(waiter.id) for waiter in waiters)


def _render_faults(faults: list[scenario_entry.Fault]) -> None:
    """Print the fault blocks as a table whose columns follow the execution order.

    The waiter columns are only shown when at least one fault block uses them.
    """
    waiters = [fault.wait_for or scenario_entry.FaultWaiters() for fault in faults]
    has_pre = any(w.pre_injection for w in waiters)
    has_post = any(w.post_injection for w in waiters)

    table = Table(title="Faults", box=box.SIMPLE_HEAVY, header_style="bold", expand=True)
    table.add_column("#", justify="right")
    if has_pre:
        table.add_column("Wait before", style="dim")
    table.add_column("Injection / targets")
    if has_post:
        table.add_column("Wait after", style="dim")

    for fault_idx, (fault, wait_for) in enumerate(zip(faults, waiters, strict=True), 1):
        cells = [str(fault_idx)]
        if has_pre:
            cells.append(_waiter_cell(wait_for.pre_injection))
        cells.append(_injection_cell(fault))
        if has_post:
            cells.append(_waiter_cell(wait_for.post_injection))
        table.add_row(*cells)

    console.print(table)


def _render_scenario(scenario: ITBenchScenario) -> None:
    """Render a scenario as a Rich man-page."""
    console.print()
    console.print(
        Panel(
            f"[bold]Scenario {scenario.id}[/bold]\n\n"
            f"[dim]domains:[/dim] {escape(', '.join(scenario.domains))}   "
            f"[dim]applications:[/dim] {escape(', '.join(scenario.application_ids))}",
            title="[bold magenta]SCENARIO[/bold magenta]",
            border_style="magenta",
        )
    )

    if scenario.entry.faults:
        _render_faults(scenario.entry.faults)


@click.command(name="scenario", help="Explain a scenario by its id.")
@click.argument("scenario_id", type=ScenarioParamType())
@detail_format_option
def explain_scenario(scenario_id: int, output_format: str) -> None:
    """Print a formatted man-page for a scenario."""
    scenario = load_scenario(scenario_id)

    if output_format != "text":
        data: dict[str, Any] = scenario.entry.model_dump(mode="json", by_alias=True, exclude_unset=True)
        emit_structured({"id": str(scenario_id), **data}, output_format)
        return

    _render_scenario(scenario)
