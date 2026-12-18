"""Run Ansible playbook steps from CLI commands."""

from contextlib import nullcontext

from rich.markup import escape

from itbench.ansible import AnsibleRunnerInvocation, AnsibleRunnerInvocationError
from itbench.cli.render import console, err_console, fail


def run_step(invocation: AnsibleRunnerInvocation, *, status: str, failure: str, verbose: bool) -> None:
    """Run one playbook invocation and exit with status 1 if it fails.

    The path of the file that records the extra variables is printed first. By default the Ansible output is hidden
    behind a spinner labelled *status*. With *verbose* the spinner is replaced by a plain line and the Ansible output
    is streamed. When the playbook fails the captured output is always printed to stderr, followed by *failure*.
    """
    console.print(f"[dim]Extra variables written to {escape(str(invocation.extra_vars_file))}[/dim]", soft_wrap=True)
    if verbose:
        console.print(f"[dim]{escape(status)}[/dim]")
    spinner = nullcontext() if verbose else console.status(status)

    try:
        with spinner:
            invocation.run(verbose=verbose)
    except AnsibleRunnerInvocationError as exc:
        if exc.output:
            err_console.print(exc.output, markup=False, highlight=False, soft_wrap=True)
        fail(f"[red]{escape(failure)} failed:[/red] {escape(str(exc))}")
