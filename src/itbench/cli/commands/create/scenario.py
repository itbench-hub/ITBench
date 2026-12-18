"""CLI command to create and scaffold a new scenario."""

from typing import Any

import click
import questionary

from rich.markup import escape

from itbench.cli.prompt import ask, require_terminal
from itbench.cli.render import console, report_written
from itbench.library.application import application_library
from itbench.library.fault import fault_library
from itbench.library.scenario import scenario_library
from itbench.models.entries.domain import ITBenchDomain
from itbench.models.entries.scenario import (
    Application,
    Environment,
    Fault,
    FaultInjection,
    FaultTarget,
    ITBenchLibraryScenarioEntry,
)
from itbench.models.kubernetes import (
    KubernetesGateway,
    KubernetesHorizontalPodAutoscaler,
    KubernetesNamespace,
    KubernetesSecret,
    KubernetesService,
    KubernetesWorkload,
)

_DOMAINS: list[str] = [domain.value for domain in ITBenchDomain]

_KIND_TO_CONSTRUCTOR = {
    "DaemonSet": lambda name, ns: KubernetesWorkload(kind="DaemonSet", name=name, namespace=ns),
    "Deployment": lambda name, ns: KubernetesWorkload(kind="Deployment", name=name, namespace=ns),
    "Gateway": lambda name, ns: KubernetesGateway(name=name, namespace=ns),
    "HorizontalPodAutoscaler": lambda name, ns: KubernetesHorizontalPodAutoscaler(name=name, namespace=ns),
    "Namespace": lambda name, _: KubernetesNamespace(name=name),
    "Secret": lambda name, ns: KubernetesSecret(name=name, namespace=ns),
    "Service": lambda name, ns: KubernetesService(name=name, namespace=ns),
    "StatefulSet": lambda name, ns: KubernetesWorkload(kind="StatefulSet", name=name, namespace=ns),
}


def _ask_target(fault_id: str) -> FaultTarget | None:
    """Prompt for a single concrete Kubernetes target for *fault_id*."""
    fault = fault_library[fault_id]
    if not fault.targets:
        # Targetless fault — no target prompt needed.
        return None

    suggested_kind = fault.targets[0].kubernetes
    kind = ask(
        questionary.select(
            "    Target kind:",
            choices=list(_KIND_TO_CONSTRUCTOR),
            default=suggested_kind if suggested_kind in _KIND_TO_CONSTRUCTOR else "Deployment",
        )
    )

    name = ask(questionary.text("    Resource name:"))
    if not name:
        name = "<name>"

    namespace: str | None = None
    if kind != "Namespace":
        namespace = ask(questionary.text("    Namespace:"))
        if not namespace:
            namespace = "<namespace>"

    return FaultTarget(kubernetes=_KIND_TO_CONSTRUCTOR[kind](name, namespace))


def _ask_fault_block() -> Fault | None:
    """Interactively build one scenario fault (a block of injections)."""
    fault_ids = sorted(fault_library.keys())
    injections: list[FaultInjection] = []
    is_collecting_injections = True

    while is_collecting_injections:
        fault_id = ask(
            questionary.autocomplete(
                "  Fault ID:",
                choices=fault_ids,
                match_middle=True,
            )
        )

        if not fault_id:
            if injections:
                is_collecting_injections = False
            else:
                console.print("[yellow]At least one fault injection is required.[/yellow]")
            continue

        if fault_id not in fault_library:
            console.print(f"[red]Unknown fault '{escape(fault_id)}'. Try again.[/red]")
            continue

        fault = fault_library[fault_id]
        console.print(f"  [dim]{escape(fault.name)} — {escape(fault.description)}[/dim]")

        targets: list[FaultTarget] = []
        if fault.targets:
            target = _ask_target(fault_id)
            if target:
                targets.append(target)
                while True:
                    if not ask(questionary.confirm("  Add another target for this injection?", default=False)):
                        break
                    extra = _ask_target(fault_id)
                    if extra:
                        targets.append(extra)

        injections.append(FaultInjection(id=fault_id, targets=targets))

        if not ask(questionary.confirm("  Add another injection to this fault block?", default=False)):
            is_collecting_injections = False

    return Fault(injections=injections) if injections else None


@click.command(name="scenario", help="Interactively create and scaffold a new scenario.")
def create_scenario_command() -> None:
    """Interactively scaffold a new scenario and an optional extra_vars file."""
    require_terminal()

    console.print("[bold blue]Create a New ITBench Scenario[/bold blue]\n")

    selected_apps = ask(
        questionary.checkbox(
            "Select applications:",
            choices=sorted(application_library.keys()),
            validate=lambda choices: True if len(choices) > 0 else "At least one application must be selected.",
        )
    )
    if not selected_apps:
        raise click.UsageError("At least one application is required.")

    applications = [Application(id=app_id) for app_id in selected_apps]

    domain_value = ask(
        questionary.select(
            "Domain:",
            choices=_DOMAINS,
            default="sre",
        )
    )
    domains = [ITBenchDomain(domain_value)]

    fault_blocks: list[Fault] = []
    console.print("\n[dim]Define fault blocks. Each block is a set of injections applied together.[/dim]")
    is_adding_fault_blocks = True

    while is_adding_fault_blocks:
        console.print(f"\n[bold]Fault block {len(fault_blocks) + 1}[/bold]")
        block = _ask_fault_block()
        if block:
            fault_blocks.append(block)
        else:
            console.print("[yellow]Empty block skipped.[/yellow]")

        is_adding_fault_blocks = ask(questionary.confirm("Add another fault block?", default=False))

    scenario = scenario_library.add(
        ITBenchLibraryScenarioEntry(
            environment=Environment(applications=applications, domains=domains),
            faults=fault_blocks,
        )
    )
    console.print()
    report_written("Created scenario", scenario.file)

    if ask(questionary.confirm("\nDo you want to add custom extra variables (extra_variables)?", default=False)):
        console.print("[dim]Enter Ansible variable overrides as key: value pairs.[/dim]")
        extra_vars: dict[str, Any] = {}
        is_adding_vars = True

        while is_adding_vars:
            key = ask(questionary.text("  Variable name:"))
            if not key:
                if extra_vars:
                    is_adding_vars = False
                continue
            value = ask(questionary.text(f"  Value for '{key}':"))
            match value.lower():
                case "true":
                    extra_vars[key] = True
                case "false":
                    extra_vars[key] = False
                case _ if value.isdigit():
                    extra_vars[key] = int(value)
                case _:
                    extra_vars[key] = value

            is_adding_vars = ask(questionary.confirm("  Add another variable?", default=False))

        if extra_vars:
            report_written("Written extra variables", scenario_library.add_extra_variables(scenario, extra_vars))
