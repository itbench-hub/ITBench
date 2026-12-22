"""Filesystem layout of the ITBench workspace, ``$HOME/.itbench``, where everything that runs produce is kept.

:class:`ITBenchWorkspace` (:data:`workspace`) composes one class for each directory it holds. Each class owns the disk
operations of its own directory and nothing above it::

    <root>/passwords/       ITBenchPasswordsWorkspace      passwords that are shared by all runs
    <root>/orchestrator/    ITBenchOrchestratorWorkspace   the output of the commands that manage the orchestrator
    <root>/runs/            ITBenchRunsWorkspace           <run id>/<scenario>/<trial>/
                            ITBenchTrialWorkspace          the contents of one trial directory
                            ITBenchFaultWorkspace          the injection record of one fault group
                            ITBenchWaiterWorkspace         the waiters of one phase of a group
                            ITBenchJobWorkspace            the record of one injection job

The orchestrator and a trial are both places where a CLI invocation writes its output, so they share
:class:`ITBenchInvocationsWorkspace`.

A run and a trial (:mod:`itbench.run`) say which run and trial they are. The classes here turn them into directories,
and rebuild them from the directory names. Building any of these classes does not touch the disk. Only the methods that
say so create, list or remove directories.
"""

import secrets
import shutil
import uuid

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from itbench.models.records import injection_record
from itbench.run import ITBenchRun, ITBenchTrial


class ITBenchPasswordsWorkspace:
    """The ``passwords`` directory: passwords that are shared by all runs, as opposed to the ones of a trial.

    Layout::

        <root>/ansible-vault   password of the Ansible Vault files
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        """Directory that holds the passwords. It may not exist."""
        return self._root

    @property
    def ansible_vault(self) -> Path:
        """The password file of Ansible Vault. It may not exist."""
        return self._root / "ansible-vault"

    def read_ansible_vault(self) -> str | None:
        """The Ansible Vault password without surrounding whitespace, or ``None`` when there is no password file."""
        if not self.ansible_vault.is_file():
            return None
        return self.ansible_vault.read_text(encoding="utf-8").strip()

    def create_ansible_vault(self, force: bool = False) -> bool:
        """Write a random Ansible Vault password that only the owner can read. Returns whether it was written.

        An existing password is kept unless *force* is set, because replacing it makes the vaulted files unreadable.
        """
        if self.ansible_vault.is_file() and not force:
            return False
        self._root.mkdir(parents=True, exist_ok=True)
        self.ansible_vault.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        self.ansible_vault.chmod(0o600)
        return True


class ITBenchInvocationsWorkspace:
    """A directory that receives the output of CLI invocations, and what is private to them.

    Layout::

        <directory>/
            .ansible/invocations/<invocation id>/   output of one CLI command
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    @property
    def directory(self) -> Path:
        """Directory of the workspace. It may not exist."""
        return self._directory

    @property
    def ansible_directory(self) -> Path:
        """Directory of what is private to the workspace and never uploaded."""
        return self._directory / ".ansible"

    @property
    def invocations_directory(self) -> Path:
        """Directory that holds the output of each CLI invocation."""
        return self.ansible_directory / "invocations"

    def invocation_directory(self, invocation_id: str) -> Path:
        """Directory of one CLI invocation. It may not exist."""
        return self.invocations_directory / invocation_id

    def ensure(self) -> Path:
        """Create the directory with its ``.ansible/invocations`` subdirectory and return it."""
        self.invocations_directory.mkdir(parents=True, exist_ok=True)
        return self._directory


class ITBenchOrchestratorWorkspace(ITBenchInvocationsWorkspace):
    """The ``orchestrator`` directory: the output of the commands that manage the orchestrator cluster.

    The orchestrator cluster does not run a trial, so these commands have no run, scenario or trial directory.
    """


class ITBenchJobWorkspace:
    """The record of one injection job, ``<index>-<id>/``: the files of the CLI, and the entries of the playbook.

    Layout::

        <directory>/
            metadata.json     what the job is
            0-status.json     written before the playbook runs
            1-status.json     written after it, and not at all when the job was cancelled
            <n>-entry.json    written by the playbook, in the order of the actions
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    @property
    def directory(self) -> Path:
        """Directory of the job. The playbook writes its entries here. It may not exist."""
        return self._directory

    def _write(self, name: str, model: BaseModel) -> None:
        (self._directory / name).write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")

    def begin(self, metadata: BaseModel, timestamp: datetime) -> None:
        """Create the directory and write ``metadata.json`` and ``0-status.json`` (``started``)."""
        self._directory.mkdir(parents=True, exist_ok=True)
        self._write("metadata.json", metadata)
        self._write(
            "0-status.json", injection_record.Status(status=injection_record.StatusType.Started, timestamp=timestamp)
        )

    def end(self, status: injection_record.StatusType, timestamp: datetime) -> None:
        """Write ``1-status.json``."""
        self._write("1-status.json", injection_record.Status(status=status, timestamp=timestamp))


class ITBenchWaiterWorkspace:
    """The waiters of one phase of a fault group, ``<phase>/``: one job directory each, and ``summary.json``."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    @property
    def directory(self) -> Path:
        """Directory of the phase. It may not exist."""
        return self._directory

    def job(self, index: int, waiter_id: str) -> ITBenchJobWorkspace:
        """The record of the waiter at *index* of the phase. It may not exist."""
        return ITBenchJobWorkspace(self._directory / f"{index}-{waiter_id}")

    def write_summary(self, summary: injection_record.Summary) -> None:
        """Write ``summary.json``, which tells ground truth when the phase ended."""
        self._directory.mkdir(parents=True, exist_ok=True)
        (self._directory / "summary.json").write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")


class ITBenchFaultWorkspace:
    """The injection record of one fault group, ``<group>-fault/``, which ``itbench generate ground-truth`` reads.

    Layout::

        <directory>/
            pre-injection/    ITBenchWaiterWorkspace
            post-injection/   ITBenchWaiterWorkspace
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    @property
    def directory(self) -> Path:
        """Directory of the group. It may not exist."""
        return self._directory

    def waiters(self, phase: injection_record.WaiterPhase) -> ITBenchWaiterWorkspace:
        """The waiters of *phase*. They may not exist."""
        return ITBenchWaiterWorkspace(self._directory / phase.value)

    def job(self, index: int, fault_id: str) -> ITBenchJobWorkspace:
        """The record of the injection at *index* of the group. It may not exist."""
        return ITBenchJobWorkspace(self._directory / f"{index}-{fault_id}")

    def write_summary(self, summary: BaseModel) -> None:
        """Write ``summary.json``, which tells ground truth when the group ended."""
        self._directory.mkdir(parents=True, exist_ok=True)
        (self._directory / "summary.json").write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")


class ITBenchTrialWorkspace(ITBenchInvocationsWorkspace):
    """The directory of one trial and what is private to it.

    Layout::

        <directory>/
            .ansible/invocations/<invocation id>/   output of one CLI command
            .ansible/passwords/<name>               generated passwords, never uploaded
            artifacts/                              what the agent runner is given: the bundle, its tokens, the salt
            <group>-fault/                          injection records
            <recorder volume name>/                 exports
            ground-truth.yaml                       written by ``itbench generate ground-truth``
    """

    @property
    def passwords_directory(self) -> Path:
        """Directory that holds the generated passwords."""
        return self.ansible_directory / "passwords"

    @property
    def artifacts_directory(self) -> Path:
        """Directory that holds the agent bundle and the files it is made of."""
        return self._directory / "artifacts"

    def fault(self, group: int) -> ITBenchFaultWorkspace:
        """The injection record of a fault group. It may not exist."""
        return ITBenchFaultWorkspace(self._directory / f"{group}-fault")

    @property
    def ground_truth_file(self) -> Path:
        """Default file of the generated ground truth. It may not exist."""
        return self._directory / "ground-truth.yaml"

    def ensure(self) -> Path:
        """Create the trial directory with its ``.ansible`` and ``artifacts`` subdirectories and return it."""
        super().ensure()
        self.passwords_directory.mkdir(parents=True, exist_ok=True)
        self.artifacts_directory.mkdir(parents=True, exist_ok=True)
        return self._directory

    def remove(self) -> bool:
        """Delete the trial with its passwords, records and exports. Returns whether it existed."""
        if not self._directory.is_dir():
            return False
        shutil.rmtree(self._directory)
        return True


class ITBenchRunsWorkspace:
    """The ``runs`` directory: ``<root>/<run id>/<scenario>/<trial>/``.

    Directories whose names are not a run id, a scenario number or a trial number are skipped when runs and trials
    are listed.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        """Directory that holds one directory for each run. It may not exist."""
        return self._root

    def directory(self, run: ITBenchRun) -> Path:
        """Directory of the trials of a run. It may not exist."""
        return self._root / str(run.id) / str(run.scenario)

    def trial(self, trial: ITBenchTrial) -> ITBenchTrialWorkspace:
        """The workspace of a trial. It may not exist."""
        return ITBenchTrialWorkspace(self.directory(trial.run) / str(trial.number))

    def add(self, run: ITBenchRun) -> Path:
        """Create the directory of a run and return it."""
        directory = self.directory(run)
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def remove(self, run: ITBenchRun) -> bool:
        """Delete a run with all its trials, and its id directory when nothing is left in it.

        Returns whether the run existed.
        """
        directory = self.directory(run)
        if not directory.is_dir():
            return False
        shutil.rmtree(directory)
        if not any(directory.parent.iterdir()):
            directory.parent.rmdir()
        return True

    def runs(self) -> list[ITBenchRun]:
        """The runs that exist, ordered by id and then by scenario. A missing workspace yields none."""
        if not self._root.is_dir():
            return []
        found = []
        for run_path in sorted(self._root.iterdir()):
            try:
                run_id = uuid.UUID(run_path.name)
            except ValueError:
                continue
            if not run_path.is_dir():
                continue
            scenarios = sorted(int(path.name) for path in run_path.iterdir() if path.is_dir() and path.name.isdigit())
            found.extend(ITBenchRun(id=run_id, scenario=scenario) for scenario in scenarios)
        return found

    def trials(self, run: ITBenchRun) -> list[ITBenchTrial]:
        """The trials of a run that exist, in order. A missing run yields none."""
        directory = self.directory(run)
        if not directory.is_dir():
            return []
        numbers = sorted(int(path.name) for path in directory.iterdir() if path.is_dir() and path.name.isdigit())
        return [run.trial(number) for number in numbers]

    def next_trial(self, run: ITBenchRun) -> ITBenchTrial:
        """The trial that follows the last one that exists. It does not exist until it is ensured."""
        return run.trial(max((trial.number for trial in self.trials(run)), default=0) + 1)


class ITBenchWorkspace:
    """The ``$HOME/.itbench`` directory, where everything that runs produce is kept.

    The root does not depend on the working directory, so the CLI finds the same passwords and exports wherever it
    runs. It is resolved on every access, so a changed ``HOME`` is followed. An explicit *root* replaces it (for tests).
    ``Path.home()`` raises ``RuntimeError`` when the home directory cannot be determined.
    """

    def __init__(self, root: Path | None = None) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        """Root of the workspace. It may not exist."""
        return self._root if self._root is not None else Path.home() / ".itbench"

    @property
    def passwords(self) -> ITBenchPasswordsWorkspace:
        """The ``passwords`` directory."""
        return ITBenchPasswordsWorkspace(self.root / "passwords")

    @property
    def orchestrator(self) -> ITBenchOrchestratorWorkspace:
        """The ``orchestrator`` directory."""
        return ITBenchOrchestratorWorkspace(self.root / "orchestrator")

    @property
    def runs(self) -> ITBenchRunsWorkspace:
        """The ``runs`` directory."""
        return ITBenchRunsWorkspace(self.root / "runs")


workspace = ITBenchWorkspace()
