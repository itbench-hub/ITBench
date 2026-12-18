"""Deploy environment command for ITBench."""

import click

from itbench.ansible import runner
from itbench.cli.environment_variables import environment_variables
from itbench.cli.options import ScenarioParamType, kubeconfig_option, load_scenario, trial_options, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console
from itbench.run import DEFAULT_SCENARIO, ITBenchTrial

# Which subsystems each ``--only`` value deploys, in order. Applications and recorders both need the tools.
# Agents run right after the tools and applications, because they patch what those install.
_STEPS: dict[str | None, tuple[str, ...]] = {
    None: ("tools", "applications", "agents", "recorders"),
    "tools": ("tools",),
    "applications": ("tools", "applications"),
    "recorders": ("tools", "recorders"),
    "agents": ("tools", "applications", "agents"),
}


@click.command(name="environment", help="Deploy the benchmark environment stack onto the cluster.")
@trial_options(scenario_type=ScenarioParamType())
@kubeconfig_option
@click.option(
    "--only",
    type=click.Choice(["tools", "applications", "recorders", "agents"]),
    default=None,
    help="Limit deployment to a specific subsystem.",
)
@verbose_option
def deploy_environment(trial: ITBenchTrial, kubeconfig: str, only: str | None, verbose: bool) -> None:
    """Deploy the benchmark environment stack (tools, applications, recorders) onto the cluster.

    Examples:

    \b
        itbench deploy environment --kubeconfig ~/.kube/config
        itbench deploy environment --scenario 5 --kubeconfig ~/.kube/config
        itbench deploy environment --only tools --kubeconfig ~/.kube/config
        itbench deploy environment --only applications --kubeconfig ~/.kube/config
        itbench deploy environment --only agents --kubeconfig ~/.kube/config
        itbench deploy environment -v --kubeconfig ~/.kube/config
    """
    scenario_id = trial.run.scenario

    scenario = None
    if scenario_id != DEFAULT_SCENARIO:
        scenario = load_scenario(scenario_id)
        console.print(f"[dim]Loaded configuration from scenario {scenario_id}[/dim]")

    environment_vars = environment_variables.build(_STEPS[only], scenario)

    invocation = runner.trial_invocation(
        "manage_environment.yaml", trial, extra_vars=environment_vars, tags=["install"], kubeconfig=kubeconfig
    )
    run_step(invocation, status="Deploying environment…", failure="Environment deploy", verbose=verbose)

    console.print("[bold green]Environment deployed successfully.[/bold green]")
