"""A run of ITBench: one scenario executed across one or more trials.

A run is named by a UUID, so it is safe as a path part, and Argo can execute many of them. It does not need the
workspace: it is given the directory that holds the runs, and its trials live below it::

    <runs directory>/<run id>/<scenario>/<trial>/

Building a run or a trial never touches the disk. Only the methods that say so create, list or remove directories.
"""

import shutil
import uuid

from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_RUN_ID = uuid.UUID(int=0)
DEFAULT_SCENARIO_NAME = "default"


@dataclass(frozen=True)
class ITBenchRun:
    """One scenario executed across one or more trials.

    A *scenario* of ``None`` is the default run, for files that do not belong to a library scenario, such as the
    ones of ``itbench undeploy environment``.
    """

    runs_directory: Path
    id: uuid.UUID = DEFAULT_RUN_ID
    scenario: int | None = None

    @classmethod
    def new(cls, runs_directory: Path, scenario: int | None = None) -> ITBenchRun:
        """A run with a new UUID. Nothing is created on disk."""
        return cls(runs_directory=runs_directory, id=uuid.uuid4(), scenario=scenario)

    @property
    def scenario_name(self) -> str:
        """The name of the scenario directory: the scenario id, or ``default``."""
        return DEFAULT_SCENARIO_NAME if self.scenario is None else str(self.scenario)

    @property
    def directory(self) -> Path:
        """Directory of the trials of this run. It may not exist."""
        return self.runs_directory / str(self.id) / self.scenario_name

    def trial(self, number: int = 1) -> ITBenchTrial:
        """The trial with this number. It may not exist."""
        return ITBenchTrial(run=self, number=number)

    def trials(self) -> list[ITBenchTrial]:
        """The trials that exist on disk, in order."""
        if not self.directory.is_dir():
            return []
        numbers = sorted(int(path.name) for path in self.directory.iterdir() if path.is_dir() and path.name.isdigit())
        return [self.trial(number) for number in numbers]

    def next_trial(self) -> ITBenchTrial:
        """The trial that follows the last one on disk."""
        return self.trial(max((trial.number for trial in self.trials()), default=0) + 1)

    def add_trial(self, number: int | None = None) -> ITBenchTrial:
        """Create a trial on disk. The next number is used when *number* is omitted."""
        trial = self.trial(number) if number is not None else self.next_trial()
        trial.ensure()
        return trial

    def remove(self) -> bool:
        """Delete the run with all its trials. Returns whether it existed."""
        if not self.directory.is_dir():
            return False
        shutil.rmtree(self.directory)
        parent = self.directory.parent
        if not any(parent.iterdir()):
            parent.rmdir()
        return True


@dataclass(frozen=True)
class ITBenchTrial:
    """One trial of a run. It holds its run, because a trial is part of a run and not a kind of run.

    Layout::

        <trial directory>/
            .ansible/invocations/<invocation id>/   output of one CLI command
            .ansible/passwords/<name>               generated passwords, never uploaded
            <group>-fault/                          injection records
            <recorder volume name>/                 exports
    """

    run: ITBenchRun
    number: int = 1

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ValueError(f"A trial number starts at 1, not {self.number}.")

    @property
    def directory(self) -> Path:
        """Directory of the trial. It may not exist."""
        return self.run.directory / str(self.number)

    @property
    def ansible_directory(self) -> Path:
        """Directory of what is private to the trial and never uploaded."""
        return self.directory / ".ansible"

    @property
    def invocations_directory(self) -> Path:
        """Directory that holds the output of each CLI invocation."""
        return self.ansible_directory / "invocations"

    @property
    def passwords_directory(self) -> Path:
        """Directory that holds the generated passwords."""
        return self.ansible_directory / "passwords"

    def variables(self) -> dict[str, Any]:
        """Extra variables that tell the playbooks which trial they work on."""
        return {
            "trial_directory": str(self.directory),
            "trial_number": self.number,
            "trial_run_id": str(self.run.id),
            "trial_scenario": self.run.scenario_name,
        }

    def ensure(self) -> Path:
        """Create the trial directory with its ``.ansible`` subdirectories and return it."""
        self.invocations_directory.mkdir(parents=True, exist_ok=True)
        self.passwords_directory.mkdir(parents=True, exist_ok=True)
        return self.directory

    def remove(self) -> bool:
        """Delete the trial with its passwords, records and exports. Returns whether it existed."""
        if not self.directory.is_dir():
            return False
        shutil.rmtree(self.directory)
        return True
