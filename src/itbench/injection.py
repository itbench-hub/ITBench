"""Run the jobs of a fault group, one playbook run each, and record them for ``itbench generate ground-truth``.

A job is one recorded playbook run: one waiter or one injection. The playbook does the work and writes the
``<n>-entry.json`` files into the record directory of the job. Everything around it is the CLI's, typed with the models
of :mod:`itbench.models.records.injection_record`: ``metadata.json`` and ``0-status.json`` before the run,
``1-status.json`` after it, and the ``summary.json`` of a phase or group. So a job that dies before its first task
still has a readable record. The files are written by the classes of :mod:`itbench.workspace`. The classes here decide
what to write.

:class:`ITBenchInjectionSession` is what the jobs of one command share: the trial, the kubeconfig and the cancel flag.
:class:`ITBenchInjectionJob` runs one job. :class:`ITBenchWaiterPhase` runs the waiters of one phase of a group in
order and stops at the first one that does not complete. :class:`ITBenchFaultGroup` runs the pre-injection waiters, the
injections, then the post-injection waiters in order.

The cancel flag is shared by all the groups of a command, which run in threads. The command sets it on
``KeyboardInterrupt``. ``ansible_runner`` only handles Ctrl-C on the main thread, so the flag is what cancels a job. A
cancelled job writes no ``1-status.json``: it stays ``started``, which ground truth reads.
"""

import os
import threading

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from itbench.ansible import AnsibleRunnerInvocationError, AnsibleRunnerStatus, runner
from itbench.models.records import injection_record
from itbench.run import ITBenchTrial
from itbench.workspace import ITBenchJobWorkspace


class ITBenchInjectionOutcome(StrEnum):
    """How a job, or a sequence of jobs, ended."""

    Canceled = "canceled"
    Completed = "completed"
    Failed = "failed"


@dataclass(frozen=True)
class ITBenchInjectionResult:
    """How a job, or a sequence of jobs, ended. *error* is set when the playbook of the job did not succeed."""

    outcome: ITBenchInjectionOutcome
    description: str = ""
    error: AnsibleRunnerInvocationError | None = None

    @property
    def completed(self) -> bool:
        """Whether the job completed, so the next one may run."""
        return self.outcome is ITBenchInjectionOutcome.Completed


@dataclass(frozen=True)
class ITBenchInjectionSession:
    """What the jobs of one command share. *cancel* is set by the command when it is interrupted."""

    trial: ITBenchTrial
    kubeconfig: str
    verbose: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)

    @property
    def cancelled(self) -> bool:
        """Whether the command was interrupted, so no further job may start."""
        return self.cancel.is_set()


def _now() -> datetime:
    return datetime.now(UTC)


class ITBenchInjectionJob:
    """One recorded playbook run of a fault group: what it is, which playbook does it, and where it is recorded."""

    def __init__(
        self,
        record: ITBenchJobWorkspace,
        metadata: BaseModel,
        playbook: str,
        extra_vars: Mapping[str, Any],
        description: str,
        tags: Sequence[str] = (),
    ) -> None:
        self._record = record
        self._metadata = metadata
        self._playbook = playbook
        self._extra_vars = extra_vars
        self._description = description
        self._tags = tuple(tags)

    def run(self, session: ITBenchInjectionSession) -> ITBenchInjectionResult:
        """Record the start, run the playbook, and record the end from the status of the run.

        ``failed`` and ``timeout`` record ``failed``, ``successful`` records ``completed`` and ``canceled`` records
        nothing. An error of this process between the two records is not a cancel: it records ``failed`` and is raised.
        """
        self._record.begin(self._metadata, _now())
        invocation = runner.trial_invocation(
            self._playbook, session.trial, extra_vars=self._extra_vars, tags=self._tags, kubeconfig=session.kubeconfig
        )
        try:
            invocation.run(verbose=session.verbose, cancel_callback=session.cancel.is_set)
        except AnsibleRunnerInvocationError as exc:
            if exc.status is AnsibleRunnerStatus.Canceled:
                return ITBenchInjectionResult(ITBenchInjectionOutcome.Canceled, self._description, exc)
            self._record.end(injection_record.StatusType.Failed, _now())
            return ITBenchInjectionResult(ITBenchInjectionOutcome.Failed, self._description, exc)
        except Exception:
            self._record.end(injection_record.StatusType.Failed, _now())
            raise
        self._record.end(injection_record.StatusType.Completed, _now())
        return ITBenchInjectionResult(ITBenchInjectionOutcome.Completed, self._description)


class ITBenchWaiterPhase:
    """The waiters of one phase of one fault group, run in order, one playbook run each.

    The record is ``<group>-fault/<phase>/<index>-<id>/`` for each waiter, and ``<phase>/summary.json``, which is
    recorded when the phase ends, also when a waiter failed or the command was interrupted.
    """

    PLAYBOOK = "execute_waiter.yaml"

    def __init__(self, session: ITBenchInjectionSession, group: int, phase: injection_record.WaiterPhase) -> None:
        self._session = session
        self._phase = phase
        self._record = runner.trial_workspace(session.trial).fault(group).waiters(phase)

    def run(self, tasks: Sequence[Mapping[str, Any]]) -> ITBenchInjectionResult:
        """Run *tasks*, the waiters of the scenario, and return how the phase ended.

        The result is the one of the first waiter that did not complete, and the waiters after it do not run. A phase
        without waiters completes and leaves no record.
        """
        if not tasks:
            return ITBenchInjectionResult(ITBenchInjectionOutcome.Completed)
        started = _now()
        try:
            for index, task in enumerate(tasks):
                if self._session.cancelled:
                    return ITBenchInjectionResult(ITBenchInjectionOutcome.Canceled, f"the {self._phase.value} waiters")
                result = self._job(index, task).run(self._session)
                if not result.completed:
                    return result
            return ITBenchInjectionResult(ITBenchInjectionOutcome.Completed)
        finally:
            self._record.write_summary(injection_record.Summary(started=started, ended=_now()))

    def _job(self, index: int, task: Mapping[str, Any]) -> ITBenchInjectionJob:
        waiter = injection_record.Waiter(id=task["id"], index=index, phase=self._phase)
        record = self._record.job(index, waiter.id)
        return ITBenchInjectionJob(
            record,
            injection_record.WaiterMetadata(waiter=waiter),
            self.PLAYBOOK,
            {"waiters_task": dict(task), "waiters_record_directory": str(record.directory)},
            f"{self._phase.value} waiter {index} ({waiter.id})",
        )


class ITBenchFaultGroup:
    """One fault group of a scenario: its pre-injection waiters, its injections and its post-injection waiters.

    The waiters and injections run as jobs of their own, one playbook run each. A waiter or an injection that does
    not complete stops the group.
    """

    PLAYBOOK = "execute_injection.yaml"

    def __init__(
        self,
        session: ITBenchInjectionSession,
        group: int,
        variables: Mapping[str, Any],
        seed: str | int | None = None,
    ) -> None:
        self._session = session
        self._group = group
        self._variables = variables
        self._seed = str(seed) if seed is not None else os.environ.get("ITBENCH_FAULT_INJECTION_SEED")
        self._record = runner.trial_workspace(session.trial).fault(group)

    def run(self) -> ITBenchInjectionResult:
        """Run the waiters and the injections of the group in order, and return how the group ended."""
        pre = ITBenchWaiterPhase(self._session, self._group, injection_record.WaiterPhase.PreInjection)
        result = pre.run(self._variables["pre_injection_tasks"])
        if not result.completed:
            return result
        result = self._inject()
        if not result.completed:
            return result
        post = ITBenchWaiterPhase(self._session, self._group, injection_record.WaiterPhase.PostInjection)
        return post.run(self._variables["post_injection_tasks"])

    def _inject(self) -> ITBenchInjectionResult:
        tasks: Sequence[Mapping[str, Any]] = self._variables["injection_tasks"]
        if not tasks:
            return ITBenchInjectionResult(ITBenchInjectionOutcome.Completed)
        started = _now()
        seed = self._seed
        try:
            for index, task in enumerate(tasks):
                if self._session.cancelled:
                    return ITBenchInjectionResult(ITBenchInjectionOutcome.Canceled, "the injections")
                result = self._job(index, task, seed).run(self._session)
                if not result.completed:
                    return result
            return ITBenchInjectionResult(ITBenchInjectionOutcome.Completed)
        finally:
            self._record.write_summary(
                injection_record.InjectionsSummary(
                    started=started,
                    ended=_now(),
                    injections=injection_record.InjectionsSummaryData(
                        count=len(tasks),
                        random=injection_record.RandomSeed(seed=int(seed) if seed and seed.isdigit() else seed),
                    ),
                )
            )

    def _job(self, index: int, task: Mapping[str, Any], seed: str | None) -> ITBenchInjectionJob:
        fault_id = task["id"]
        fault = injection_record.Fault(group=self._group, id=fault_id, index=index)
        targets = [injection_record.Target.model_validate(t) for t in task.get("targets", [])]
        metadata = injection_record.Metadata(fault=fault, targets=targets)
        record = self._record.job(index, fault_id)
        extra_vars: dict[str, Any] = {
            "faults_injection_group": self._group,
            "faults_injection_task": dict(task),
            "injection_task": dict(task),
            "faults_record_directory": {"path": str(record.directory)},
        }
        if seed is not None:
            # Each injection chooses on its own, and the same run seed repeats the same choices.
            extra_vars["faults_random_injection_seed"] = f"{seed}-{self._group}-{index}-{fault_id}"
        return ITBenchInjectionJob(
            record,
            metadata,
            self.PLAYBOOK,
            extra_vars,
            f"injection {index} ({fault_id})",
            tags=["inject"],
        )
