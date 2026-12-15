"""Ansible runner utilities for ITBench CLI commands."""

import json
import os
import sys
import uuid

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import ansible_runner

from ansible_runner.exceptions import AnsibleRunnerException

from itbench.paths import repository, workspace
from itbench.run import ITBenchTrial


class PlaybookError(RuntimeError):
    """A playbook exited with a non-zero return code.

    *output* holds the captured Ansible output. It is empty when the output was already streamed
    to the terminal (verbose mode).
    """

    def __init__(self, playbook: str, rc: int, artifact_dir: Path, output: str = "") -> None:
        super().__init__(f"Playbook '{playbook}' failed with return code {rc}. See artifacts in {artifact_dir}")
        self.playbook = playbook
        self.rc = rc
        self.artifact_dir = artifact_dir
        self.output = output


def invocation_directory(invocation_id: str, trial: ITBenchTrial | None = None) -> Path:
    """Directory that holds the artifacts of the CLI invocation identified by *invocation_id*.

    Without a *trial* the invocation belongs to trial 1 of the default run.
    """
    return (trial or workspace.run().trial()).invocations_directory / invocation_id


def create_invocation(extra_vars: Mapping[str, Any], trial: ITBenchTrial | None = None) -> tuple[str, Path]:
    """Create an invocation directory and record *extra_vars* in it as ``extra_vars.json``.

    Returns the new invocation id and the path of the written file.
    """
    invocation_id = str(uuid.uuid4())
    artifact_dir = invocation_directory(invocation_id, trial)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    extra_vars_file = artifact_dir / "extra_vars.json"
    extra_vars_file.write_text(json.dumps(extra_vars, indent=2), encoding="utf-8")
    return invocation_id, extra_vars_file


def _captured_output(runner: ansible_runner.Runner) -> str:
    """Read the Ansible output that was written to the run artifacts, or ``""`` when unavailable."""
    try:
        handle = runner.stdout
    except AnsibleRunnerException:
        return ""
    try:
        return handle.read()
    finally:
        handle.close()


def run_playbook(
    playbook: str,
    extra_vars: dict | None = None,
    tags: list[str] | None = None,
    invocation_id: str | None = None,
    verbose: bool = False,
    kubeconfig: str | None = None,
    trial: ITBenchTrial | None = None,
) -> ansible_runner.Runner:
    """Invoke an Ansible playbook via ansible-runner.

    Args:
        playbook: Playbook filename relative to the SRE project directory
                  (e.g. ``"manage_environment.yaml"``).
        extra_vars: Optional dictionary of extra variables passed to the playbook.
        tags: Optional list of Ansible tags to limit task execution.
        invocation_id: Optional invocation identifier; a UUID is generated when omitted.
        verbose: Stream the Ansible output to the terminal. When false the output is
                 captured and only attached to the error if the playbook fails.
        kubeconfig: Optional absolute path to a kubeconfig file.
        trial: The trial whose directory receives the output and whose location the playbook is told
               about. Defaults to trial 1 of the default run.

    Returns:
        The :class:`ansible_runner.Runner` instance after the run completes.

    Raises:
        PlaybookError: If the playbook exits with a non-zero return code.
    """
    trial = trial or workspace.run().trial()
    trial.ensure()
    invocation_id = invocation_id or str(uuid.uuid4())
    artifact_dir = invocation_directory(invocation_id, trial)
    artifact_dir.mkdir(parents=True, exist_ok=True)

    cmdline_args: list[str] = []
    if tags:
        cmdline_args += ["--tags", ",".join(tags)]

    envvars = dict(os.environ)
    ansible_cfg = repository.ansible_config
    if ansible_cfg.exists():
        envvars.setdefault("ANSIBLE_CONFIG", str(ansible_cfg))
    if kubeconfig:
        envvars["K8S_AUTH_KUBECONFIG"] = str(kubeconfig)

    extravars = {
        "ansible_python_interpreter": sys.executable,
        **trial.variables(),
        **(extra_vars or {}),
    }

    # A per-invocation private data dir keeps ansible-runner from loading stale ``env/`` files
    # (``cmdline``, ``extravars``, ``envvars``, ...) left in the project directory.
    runner = ansible_runner.run(
        private_data_dir=str(artifact_dir),
        project_dir=str(repository.ansible_project),
        inventory=str(repository.inventory),
        playbook=playbook,
        extravars=extravars,
        cmdline=" ".join(cmdline_args) if cmdline_args else None,
        artifact_dir=str(artifact_dir),
        quiet=not verbose,
        envvars=envvars,
    )

    if runner.rc != 0:
        raise PlaybookError(playbook, runner.rc, artifact_dir, "" if verbose else _captured_output(runner))

    return runner
