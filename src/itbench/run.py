"""A run of ITBench: one scenario executed across one or more trials.

A run is named by a UUID, so it is safe as a path part, and Argo can execute many of them. A run and a trial only say
which run and trial they are. They hold no path and never touch the disk. :mod:`itbench.workspace` turns them into
directories.
"""

import uuid

from dataclasses import dataclass
from typing import Any

DEFAULT_RUN_ID = uuid.UUID(int=0)
DEFAULT_SCENARIO = 0


@dataclass(frozen=True)
class ITBenchRun:
    """One scenario executed across one or more trials.

    Scenario 0 is the default run, for files that do not belong to a library scenario, such as the ones of
    ``itbench undeploy environment``. The library numbers its scenarios from 1.
    """

    id: uuid.UUID = DEFAULT_RUN_ID
    scenario: int = DEFAULT_SCENARIO

    @classmethod
    def new(cls, scenario: int = DEFAULT_SCENARIO) -> ITBenchRun:
        """A run with a new UUID."""
        return cls(id=uuid.uuid4(), scenario=scenario)

    def trial(self, number: int = 1) -> ITBenchTrial:
        """The trial of this run with this number."""
        return ITBenchTrial(run=self, number=number)


@dataclass(frozen=True)
class ITBenchTrial:
    """One trial of a run. It holds its run, because a trial is part of a run and not a kind of run."""

    run: ITBenchRun
    number: int = 1

    def __post_init__(self) -> None:
        if self.number < 1:
            raise ValueError(f"A trial number starts at 1, not {self.number}.")

    def variables(self) -> dict[str, Any]:
        """Extra variables that tell the playbooks which trial they work on."""
        return {
            "trial_number": self.number,
            "trial_run_id": str(self.run.id),
            "trial_scenario": str(self.run.scenario),
        }
