"""Execution of the Ansible playbooks of the CLI commands, and the Ansible Vault encryption of their variables.

:class:`AnsibleRunner` (:data:`runner`) knows where the playbooks, the inventory and ``ansible.cfg`` are
(:mod:`itbench.repository`) and where the output goes (:mod:`itbench.workspace`). It hands out one
:class:`AnsibleRunnerInvocation` for each playbook run: an :class:`AnsibleRunnerTrialInvocation` for a trial of the
environment cluster, and an :class:`AnsibleRunnerOrchestratorInvocation` for the orchestrator cluster, which has no
trial. Building either does not touch the disk. Only :meth:`AnsibleRunnerInvocation.run` creates directories and files.

:class:`AnsibleVault` (:data:`vault`) encrypts values with the password of the workspace, so that the files that the
CLI generates for the playbooks can hold secrets. The benchmark runner image does not use it.
"""

import json
import os
import sys
import uuid

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import ansible_runner
import yaml

from ansible.parsing.vault import VaultLib, VaultSecret
from ansible_runner.exceptions import AnsibleRunnerException

from itbench.repository import ITBenchRepository, repository
from itbench.run import ITBenchTrial
from itbench.workspace import (
    ITBenchInvocationsWorkspace,
    ITBenchOrchestratorWorkspace,
    ITBenchTrialWorkspace,
    ITBenchWorkspace,
    workspace,
)


class AnsibleRunnerError(RuntimeError):
    """Base class for errors raised by ITBench Ansible runner operations.

    Not to be confused with :class:`ansible_runner.exceptions.AnsibleRunnerException`,
    which is raised internally by the ``ansible_runner`` package.
    """


class AnsibleRunnerStatus(StrEnum):
    """How a playbook run ended, as :class:`ansible_runner.Runner` names it (``Runner.status``).

    ``Timeout`` only happens when a timeout is passed to ``ansible_runner.run``, which the CLI does not do.
    """

    Canceled = "canceled"
    Failed = "failed"
    Successful = "successful"
    Timeout = "timeout"


class AnsibleRunnerInvocationError(AnsibleRunnerError):
    """A playbook exited with a non-zero return code.

    *status* tells a failed playbook from a cancelled one, which both have a non-zero return code. *output* holds the
    captured Ansible output. It is empty when the output was already streamed to the terminal (verbose mode).
    """

    def __init__(
        self,
        playbook: str,
        rc: int,
        artifact_dir: Path,
        output: str = "",
        status: AnsibleRunnerStatus = AnsibleRunnerStatus.Failed,
    ) -> None:
        super().__init__(
            f"Playbook '{playbook}' ended with status '{status}' and return code {rc}. See artifacts in {artifact_dir}"
        )
        self.playbook = playbook
        self.rc = rc
        self.artifact_dir = artifact_dir
        self.output = output
        self.status = status


class AnsibleRunner:
    """Where the playbooks run from and where their output goes.

    The Ansible project, the inventory and ``ansible.cfg`` come from a repository, and the output directories
    from a workspace. Both are resolved on every access, so a changed environment is followed.
    """

    def __init__(self, repository: ITBenchRepository, workspace: ITBenchWorkspace) -> None:
        self._repository = repository
        self._workspace = workspace

    @property
    def project(self) -> Path:
        """The Ansible project that holds the playbooks."""
        return self._repository.ansible_project

    @property
    def inventory(self) -> Path:
        """The Ansible inventory."""
        return self._repository.inventory

    @property
    def config(self) -> Path:
        """The ``ansible.cfg`` that the playbooks run with."""
        return self._repository.ansible_config

    def trial_workspace(self, trial: ITBenchTrial) -> ITBenchTrialWorkspace:
        """The directory of a trial, which receives the output of its invocations. It may not exist."""
        return self._workspace.runs.trial(trial)

    def orchestrator_workspace(self) -> ITBenchOrchestratorWorkspace:
        """The directory that receives the output of the orchestrator invocations. It may not exist."""
        return self._workspace.orchestrator

    def trial_invocation(
        self,
        playbook: str,
        trial: ITBenchTrial,
        extra_vars: Mapping[str, Any] | None = None,
        tags: Sequence[str] = (),
        kubeconfig: str | None = None,
    ) -> AnsibleRunnerTrialInvocation:
        """One run of *playbook*, a filename relative to the Ansible project, for a trial of the environment cluster.

        It does not run until :meth:`AnsibleRunnerInvocation.run`.
        """
        return AnsibleRunnerTrialInvocation(
            runner=self,
            playbook=playbook,
            trial=trial,
            extra_vars=extra_vars or {},
            tags=tuple(tags),
            kubeconfig=kubeconfig,
        )

    def orchestrator_invocation(
        self,
        playbook: str,
        extra_vars: Mapping[str, Any] | None = None,
        tags: Sequence[str] = (),
        kubeconfig: str | None = None,
    ) -> AnsibleRunnerOrchestratorInvocation:
        """One run of *playbook*, a filename relative to the Ansible project, against the orchestrator cluster.

        It does not run until :meth:`AnsibleRunnerInvocation.run`.
        """
        return AnsibleRunnerOrchestratorInvocation(
            runner=self,
            playbook=playbook,
            extra_vars=extra_vars or {},
            tags=tuple(tags),
            kubeconfig=kubeconfig,
        )


@dataclass(frozen=True)
class AnsibleRunnerInvocation(ABC):
    """One playbook run: what it runs and where its output goes. The subclasses say which workspace receives it.

    *extra_vars* are passed to the playbook and recorded in ``extra_vars.json`` next to the output. *tags* limit the
    tasks that run. *kubeconfig* is the path of the kubeconfig file the playbook uses. The id names the directory of
    the output and is generated for each invocation.
    """

    runner: AnsibleRunner
    playbook: str
    extra_vars: Mapping[str, Any] = field(default_factory=dict)
    tags: tuple[str, ...] = ()
    kubeconfig: str | None = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @staticmethod
    def _captured_output(result: ansible_runner.Runner) -> str:
        """Read the Ansible output that was written to the run artifacts, or ``""`` when unavailable."""
        try:
            handle = result.stdout
        except AnsibleRunnerException:
            return ""
        try:
            return handle.read()
        finally:
            handle.close()

    @property
    @abstractmethod
    def workspace(self) -> ITBenchInvocationsWorkspace:
        """The workspace that receives the output of this invocation. It may not exist."""

    @property
    def directory(self) -> Path:
        """Directory that holds the output of this invocation. It may not exist."""
        return self.workspace.invocation_directory(self.id)

    @property
    def extra_vars_file(self) -> Path:
        """The file that records *extra_vars*. It may not exist."""
        return self.directory / "extra_vars.json"

    def workspace_variables(self) -> dict[str, Any]:
        """Extra variables that tell the playbook where its workspace keeps its files. None unless overridden."""
        return {}

    def variables(self) -> dict[str, Any]:
        """The extra variables of the playbook: the interpreter, the workspace variables, then *extra_vars*."""
        return {
            "ansible_python_interpreter": sys.executable,
            **self.workspace_variables(),
            **self.extra_vars,
        }

    def environment(self) -> dict[str, str]:
        """The environment of the playbook: this process', ``ansible.cfg`` unless one is set, and the kubeconfig."""
        environment = dict(os.environ)
        environment.setdefault("ANSIBLE_CONFIG", str(self.runner.config))
        if self.kubeconfig:
            environment["K8S_AUTH_KUBECONFIG"] = str(self.kubeconfig)
        return environment

    def run(self, verbose: bool = False, cancel_callback: Callable[[], bool] | None = None) -> ansible_runner.Runner:
        """Create the workspace and invocation directories, record *extra_vars* and run the playbook.

        Args:
            verbose: Stream the Ansible output to the terminal. When false the output is
                     captured and only attached to the error if the playbook fails.
            cancel_callback: Polled while the playbook runs. When it returns true the run is cancelled and ends with
                             the status ``canceled``. Passing one replaces the SIGINT and SIGTERM handlers that
                             ``ansible_runner`` installs, which it does on the main thread only. So a caller that
                             runs playbooks in threads sets its own flag on ``KeyboardInterrupt`` and passes it here.

        Returns:
            The :class:`ansible_runner.Runner` instance after the run completes.

        Raises:
            AnsibleRunnerInvocationError: If the playbook exits with a non-zero return code. Its ``status`` says
                                          whether the run failed, timed out or was cancelled.
        """
        self.workspace.ensure()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.extra_vars_file.write_text(json.dumps(dict(self.extra_vars), indent=2), encoding="utf-8")

        # A per-invocation private data dir keeps ansible-runner from loading stale ``env/`` files
        # (``cmdline``, ``extravars``, ``envvars``, ...) left in the project directory.
        result = ansible_runner.run(
            private_data_dir=str(self.directory),
            project_dir=str(self.runner.project),
            inventory=str(self.runner.inventory),
            playbook=self.playbook,
            extravars=self.variables(),
            cmdline=f"--tags {','.join(self.tags)}" if self.tags else None,
            artifact_dir=str(self.directory),
            quiet=not verbose,
            envvars=self.environment(),
            cancel_callback=cancel_callback,
        )

        if result.rc != 0:
            output = "" if verbose else self._captured_output(result)
            status = AnsibleRunnerStatus(result.status)
            raise AnsibleRunnerInvocationError(self.playbook, result.rc, self.directory, output, status)

        return result


@dataclass(frozen=True)
class AnsibleRunnerTrialInvocation(AnsibleRunnerInvocation):
    """One playbook run against the environment cluster, for one trial. Its output goes to the trial workspace."""

    trial: ITBenchTrial = field(kw_only=True)

    @property
    def workspace(self) -> ITBenchTrialWorkspace:
        """The directory of the trial. It may not exist."""
        return self.runner.trial_workspace(self.trial)

    def workspace_variables(self) -> dict[str, Any]:
        """``itbench_trial_workspace_directory``: the ``records``, ``passwords`` and ``artifacts`` directories."""
        trial_workspace = self.workspace
        return {
            "itbench_trial_workspace_directory": {
                "artifacts": str(trial_workspace.artifacts_directory),
                "passwords": str(trial_workspace.passwords_directory),
                "records": str(trial_workspace.directory),
            },
        }


@dataclass(frozen=True)
class AnsibleRunnerOrchestratorInvocation(AnsibleRunnerInvocation):
    """One playbook run against the orchestrator cluster. It has no trial, so its output goes to the orchestrator."""

    @property
    def workspace(self) -> ITBenchOrchestratorWorkspace:
        """The orchestrator directory. It may not exist."""
        return self.runner.orchestrator_workspace()


class VaultEncryptedUnicode(str):
    """String subclass representing an Ansible Vault encrypted value."""


class VaultDumper(yaml.SafeDumper):
    """YAML safe dumper that formats VaultEncryptedUnicode as `!vault |`."""


def _vault_representer(dumper: yaml.SafeDumper, data: VaultEncryptedUnicode) -> yaml.ScalarNode:
    return dumper.represent_scalar("!vault", str(data), style="|")


VaultDumper.add_representer(VaultEncryptedUnicode, _vault_representer)


class AnsibleVaultError(RuntimeError):
    """The Ansible Vault password file does not exist."""

    def __init__(self, password_file: Path) -> None:
        super().__init__(
            f"Ansible Vault password file not found: {password_file}\n"
            "Run `itbench generate passwords ansible-vault` to create it."
        )
        self.password_file = password_file


class AnsibleVault:
    """Encrypts values with the Ansible Vault password of the workspace, ``passwords/ansible-vault``.

    The password is read on every call, so a password that is created or replaced later is followed. ``ansible.cfg``
    names the same file for the playbooks that read the encrypted values.
    """

    def __init__(self, workspace: ITBenchWorkspace) -> None:
        self._workspace = workspace

    @staticmethod
    def dump(data: Mapping[str, Any]) -> str:
        """Dump *data* as a YAML document, with :class:`VaultEncryptedUnicode` values as ``!vault |``."""
        return yaml.dump(data, Dumper=VaultDumper, default_flow_style=False, explicit_start=True, sort_keys=False)

    @property
    def password_file(self) -> Path:
        """The file that holds the password. It may not exist."""
        return self._workspace.passwords.ansible_vault

    def encrypt(self, plaintext: str) -> VaultEncryptedUnicode:
        """Return a ``$ANSIBLE_VAULT`` encrypted string for *plaintext*.

        Raises:
            AnsibleVaultError: If the password file does not exist.
        """
        password = self._workspace.passwords.read_ansible_vault()
        if password is None:
            raise AnsibleVaultError(self.password_file)
        vault_lib = VaultLib(secrets=[("default", VaultSecret(password.encode()))])
        return VaultEncryptedUnicode(vault_lib.encrypt(plaintext).decode().strip() + "\n")


runner = AnsibleRunner(repository, workspace)
vault = AnsibleVault(workspace)
