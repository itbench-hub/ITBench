"""Generate bundle command for ITBench."""

import click

from rich.markup import escape

from itbench.ansible import runner
from itbench.bundle import ITBenchAgentBundle, ITBenchAgentBundleError
from itbench.cli.options import kubeconfig_option, trial_options, verbose_option
from itbench.cli.playbook import run_step
from itbench.cli.render import console, fail
from itbench.run import ITBenchTrial


@click.command(name="bundle", help="Generate the MCP endpoints and agent kubeconfigs for the agent runner.")
@trial_options()
@kubeconfig_option
@verbose_option
def generate_bundle_command(trial: ITBenchTrial, kubeconfig: str, verbose: bool) -> None:
    """Generate the bundle an agent runner needs: MCP endpoints, the CA certificate and a kubeconfig for each agent.

    Runs the `generate` tasks of the agents role, which write the MCP endpoints and a new token for each agent that
    `deploy environment` created into the artifacts directory of the trial, and then joins them into `bundle.json`
    there. A server that is not installed, or an agent that was not deployed, is null. The tokens last as long as
    `agents_diagnosis_duration` and `agents_remediation_duration` say, 15 and 10 minutes by default, and cannot be
    revoked. The files are readable by you only.

    Examples:

    \b
        itbench generate bundle --kubeconfig ~/.kube/config
        itbench generate bundle --scenario 5 --trial 2 --kubeconfig ~/.kube/config
    """
    invocation = runner.trial_invocation(
        "manage_environment.yaml",
        trial,
        extra_vars={
            "environment_tool_management_enabled": False,
            "environment_application_management_enabled": False,
            "environment_agent_management_enabled": True,
            "environment_recorder_management_enabled": False,
        },
        tags=["generate"],
        kubeconfig=kubeconfig,
    )
    run_step(invocation, status="Generating bundle…", failure="Bundle generation", verbose=verbose)

    try:
        path = ITBenchAgentBundle(runner.trial_workspace(trial)).generate(kubeconfig)
    except ITBenchAgentBundleError as exc:
        fail(f"[red]Bundle generation failed:[/red] {escape(str(exc))}")

    console.print(f"[bold green]Bundle written to {escape(str(path))}.[/bold green]", soft_wrap=True)
