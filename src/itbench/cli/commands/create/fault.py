"""CLI command to create and scaffold a new fault."""

import click
import questionary

from jinja2 import Template

from itbench.cli.prompt import ask, require_terminal
from itbench.cli.render import console, report_written
from itbench.library.fault import fault_library
from itbench.models.entries.fault import (
    ITBenchLibraryFaultEntry,
    PrometheusAlertNames,
    PrometheusAlertSignal,
    PrometheusSignals,
    Signals,
    Tags,
    TargetReference,
)
from itbench.models.entries.platform import ITBenchPlatform
from itbench.models.kubernetes import KubernetesObjectKind
from itbench.repository import repository

_INJECT_TASK_TEMPLATE = Template("""\
---
- name: Print message
  ansible.builtin.debug:
    msg: This fault injection ({{ fault_id }}) is unimplemented.
""")

_KIND_TO_MODEL: dict[str, KubernetesObjectKind] = {
    "DaemonSet": KubernetesObjectKind.KubernetesWorkload,
    "Deployment": KubernetesObjectKind.KubernetesWorkload,
    "Gateway": KubernetesObjectKind.KubernetesGateway,
    "HorizontalPodAutoscaler": KubernetesObjectKind.KubernetesHorizontalPodAutoscaler,
    "Namespace": KubernetesObjectKind.KubernetesNamespace,
    "Secret": KubernetesObjectKind.KubernetesSecret,
    "Service": KubernetesObjectKind.KubernetesService,
    "StatefulSet": KubernetesObjectKind.KubernetesWorkload,
}


@click.command(name="fault", help="Interactively create and scaffold a new fault.")
def create_fault_command() -> None:
    """Interactively scaffold a new fault entry and its associated Ansible task."""
    require_terminal()

    console.print("[bold blue]Create a new ITBench fault[/bold blue]\n")

    name = ask(questionary.text("Fault name:"))
    if not name:
        raise click.UsageError("Fault name is required.")

    description = ask(questionary.text("Description:"))
    if not description:
        raise click.UsageError("Fault description is required.")

    expectation = ask(questionary.text("Expectation (symptoms/behavior):"))
    if not expectation:
        raise click.UsageError("Fault expectation is required.")

    platform_choice = ask(
        questionary.select(
            "Platform:",
            choices=[p.value for p in ITBenchPlatform],
            default=ITBenchPlatform.Kubernetes.value,
        )
    )

    selected_tags = ask(
        questionary.checkbox(
            "Select tags:",
            choices=[t.value for t in Tags],
            validate=lambda choices: True if len(choices) > 0 else "At least one tag must be selected.",
        )
    )

    resources: list[str] = []
    console.print("\n[dim]Enter resource links (e.g. documentation, GitHub issues):[/dim]")
    while True:
        link = ask(questionary.text("Link URL (leave empty to finish):")).strip()
        if not link:
            break
        resources.append(link)

    selected_alerts = ask(
        questionary.checkbox(
            "Select alerts:",
            choices=[a.value for a in PrometheusAlertNames],
            validate=lambda choices: True if len(choices) > 0 else "At least one alert must be selected.",
        )
    )

    console.print("\n[dim]Targets are ordered.[/dim]")
    target_refs: list[TargetReference] = []
    while True:
        kind = ask(
            questionary.select(f"Target {len(target_refs) + 1} kind:", choices=list(_KIND_TO_MODEL)),
        )
        target_refs.append(TargetReference(kubernetes=_KIND_TO_MODEL[kind]))
        if not ask(questionary.confirm("Add another target?", default=False)):
            break

    fault = ITBenchLibraryFaultEntry(
        name=name,
        description=description,
        expectation=expectation,
        platform=ITBenchPlatform(platform_choice),
        tags=[Tags(t) for t in selected_tags],
        resources=resources,
        signals=Signals(
            prometheus=PrometheusSignals(
                alerts=[PrometheusAlertSignal(name=PrometheusAlertNames(a)) for a in selected_alerts]
            ),
        ),
        targets=target_refs,
    )

    report_written("Created fault at", fault_library.add(fault))

    task_path = repository.add_fault_task(fault.id, _INJECT_TASK_TEMPLATE.render(fault_id=fault.id))
    report_written("Scaffolded Ansible task at", task_path)
