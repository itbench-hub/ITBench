"""Filesystem locations used by ITBench.

There are two roots, each described by one class and each with one shared instance:

* :class:`ITBenchRepository` (:data:`repository`) describes the ITBench repository: the ``library/`` directory
  (faults, applications, scenarios) and the Ansible project live at the root of the repository rather than inside
  the Python package. It also adds the files of new library entries.
* :class:`ITBenchWorkspace` (:data:`workspace`) describes ``$HOME/.itbench``, where everything a run produces is
  kept: passwords, injection records, exports and the output of every CLI invocation. It hands out the runs, and the
  runs hand out their trials (see :mod:`itbench.run`).
"""

import os
import uuid

from pathlib import Path

from itbench.run import DEFAULT_RUN_ID, DEFAULT_SCENARIO_NAME, ITBenchRun

REPOSITORY_PATH_ENV_VAR = "ITBENCH_REPOSITORY_PATH"
LIBRARY_PATH_ENV_VAR = "ITBENCH_LIBRARY_PATH"
REPOSITORY_MARKER = ".github"

_SOURCE_REPOSITORY = Path(__file__).parents[2]


class ITBenchRepository:
    """Locations of the repository-level files that the CLI reads and writes.

    The repository root is resolved on every access, in this order:

    1. The explicit *root* passed to the constructor.
    2. The ``ITBENCH_REPOSITORY_PATH`` environment variable.
    3. The closest directory above this file that contains ``.github/``.
    4. The directory containing ``src/``, when no directory above this file contains ``.github/``.

    The library normally lives in ``<root>/library``. ``ITBENCH_LIBRARY_PATH`` can point it elsewhere, for
    example at a library that was downloaded separately from the repository (such as by an init container).
    """

    def __init__(self, root: Path | None = None) -> None:
        self._root = root

    @staticmethod
    def _find_root(start: Path) -> Path:
        """The closest directory at or above *start* that contains the repository marker."""
        for candidate in (start, *start.parents):
            if (candidate / REPOSITORY_MARKER).is_dir():
                return candidate
        return _SOURCE_REPOSITORY

    @property
    def root(self) -> Path:
        """Root of the repository."""
        if self._root is not None:
            return self._root
        override = os.environ.get(REPOSITORY_PATH_ENV_VAR)
        if override:
            return Path(override).expanduser().resolve()
        return self._find_root(Path(__file__).resolve().parent)

    @property
    def ansible_config(self) -> Path:
        """The ``ansible.cfg`` file."""
        return self.root / "ansible.cfg"

    @property
    def library(self) -> Path:
        """Root of the library: ``ITBENCH_LIBRARY_PATH`` if set, otherwise ``<root>/library``."""
        override = os.environ.get(LIBRARY_PATH_ENV_VAR)
        if override:
            return Path(override).expanduser().resolve()
        return self.root / "library"

    @property
    def faults(self) -> Path:
        """Directory containing fault definitions."""
        return self.library / "faults"

    @property
    def applications(self) -> Path:
        """Directory containing application definitions."""
        return self.library / "applications"

    @property
    def scenarios(self) -> Path:
        """Directory containing numbered scenario directories."""
        return self.library / "scenarios"

    @property
    def schemas(self) -> Path:
        """Directory that generated JSON schemas are written to."""
        return self.root / "schemas" / "json"

    @property
    def documentation(self) -> Path:
        """Directory that generated library documentation is written to."""
        return self.root / "documentation" / "library"

    @property
    def ansible_project(self) -> Path:
        """Ansible project containing the ``manage_*.yaml`` playbooks."""
        return self.root / "project"

    @property
    def faults_role_tasks(self) -> Path:
        """Directory of the ``faults`` role tasks, one ``inject_<fault>.yaml`` for each fault."""
        return self.ansible_project / "roles" / "faults" / "tasks"

    @property
    def inventory(self) -> Path:
        """Ansible inventory directory (``inventory.yaml``, ``group_vars`` and ``host_vars``)."""
        return self.root / "inventory"

    @property
    def group_vars(self) -> Path:
        """Ansible inventory ``group_vars`` directory."""
        return self.inventory / "group_vars"

    @property
    def tools_defaults(self) -> Path:
        """Default variables of the ``tools`` role."""
        return self.ansible_project / "roles" / "tools" / "defaults" / "main"

    @property
    def applications_defaults(self) -> Path:
        """Default variables of the ``applications`` role."""
        return self.ansible_project / "roles" / "applications" / "defaults" / "main"

    @property
    def recorders_defaults(self) -> Path:
        """Default variables of the ``recorders`` role."""
        return self.ansible_project / "roles" / "recorders" / "defaults" / "main"

    def group_vars_file(self, group: str, name: str) -> Path:
        """The group variables file ``<group_vars>/<group>/<name>.yaml``. It may not exist."""
        return self.group_vars / group / f"{name}.yaml"

    def scenario_ids(self) -> list[int]:
        """The ids of the scenario directories in the library, in numeric order. A missing library yields none."""
        if not self.scenarios.is_dir():
            return []
        return sorted(int(path.name) for path in self.scenarios.iterdir() if path.is_dir() and path.name.isdigit())

    def contains_scenario(self, scenario_id: int) -> bool:
        """Whether the library has a scenario with this id."""
        return scenario_id in self.scenario_ids()

    def next_available_scenario_id(self) -> int:
        """The id that the next added scenario gets."""
        return max(self.scenario_ids(), default=0) + 1

    def scenario_directory(self, scenario_id: int) -> Path | None:
        """Directory of a scenario, or ``None`` when the library has no such scenario."""
        path = self.scenarios / str(scenario_id)
        return path if path.is_dir() else None

    def scenario_file(self, scenario_id: int) -> Path | None:
        """The ``scenario.yaml`` of a scenario, or ``None`` when the scenario or the file is missing."""
        directory = self.scenario_directory(scenario_id)
        path = directory / "scenario.yaml" if directory else None
        return path if path and path.is_file() else None

    def scenario_extra_variables_file(self, scenario_id: int) -> Path | None:
        """The ``extra_variables.yaml`` of a scenario, or ``None`` when the scenario has none."""
        directory = self.scenario_directory(scenario_id)
        path = directory / "extra_variables.yaml" if directory else None
        return path if path and path.is_file() else None

    def add_scenario(self, content: str) -> tuple[int, Path]:
        """Write *content* as the ``scenario.yaml`` of a new scenario. Returns its id and the file."""
        scenario_id = self.next_available_scenario_id()
        path = self.scenarios / str(scenario_id) / "scenario.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return scenario_id, path

    def add_scenario_extra_variables(self, scenario_id: int, content: str) -> Path:
        """Write *content* as the ``extra_variables.yaml`` of a scenario."""
        path = self.scenarios / str(scenario_id) / "extra_variables.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def fault_file(self, fault_id: str) -> Path:
        """The library file of a fault. It may not exist."""
        return self.faults / f"{fault_id}.yaml"

    def fault_task_file(self, fault_id: str) -> Path:
        """The ``faults`` role task that injects a fault. It may not exist."""
        return self.faults_role_tasks / f"inject_{fault_id.replace('-', '_')}.yaml"

    def add_fault(self, fault_id: str, content: str) -> Path:
        """Write *content* as the library file of a fault, replacing an existing one."""
        path = self.fault_file(fault_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def add_fault_task(self, fault_id: str, content: str) -> Path:
        """Write *content* as the injection task of a fault. An existing task is kept, because it gets edited."""
        path = self.fault_task_file(fault_id)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return path


class ITBenchWorkspace:
    """The ``$HOME/.itbench`` directory, where everything that runs produce is kept.

    The root does not depend on the working directory, so the CLI finds the same passwords and exports wherever it
    runs. An explicit *root* replaces it (for tests). ``Path.home()`` raises ``RuntimeError`` when the home directory
    cannot be determined.

    Layout, with the contents of a trial described in :class:`itbench.run.ITBenchTrial`::

        <root>/runs/<run id>/<scenario>/<trial>/

    Handing out a run does not touch the disk. :meth:`add_run` creates its directory, and :meth:`runs` lists the ones
    that exist. A run deletes itself with :meth:`itbench.run.ITBenchRun.remove`.
    """

    def __init__(self, root: Path | None = None) -> None:
        self._root = root

    @staticmethod
    def _scenario_from_name(name: str) -> tuple[bool, int | None]:
        """Whether a directory name is a scenario directory, and the scenario it names (``None`` for the default)."""
        if name.isdigit():
            return True, int(name)
        return name == DEFAULT_SCENARIO_NAME, None

    @property
    def root(self) -> Path:
        """Root of the workspace."""
        return self._root if self._root is not None else Path.home() / ".itbench"

    @property
    def runs_directory(self) -> Path:
        """Directory that holds one directory for each run."""
        return self.root / "runs"

    def run(self, run_id: uuid.UUID = DEFAULT_RUN_ID, scenario: int | None = None) -> ITBenchRun:
        """A run of this workspace. It may not exist."""
        return ITBenchRun(runs_directory=self.runs_directory, id=run_id, scenario=scenario)

    def new_run(self, scenario: int | None = None) -> ITBenchRun:
        """A run with a new UUID. It does not exist until it is added."""
        return ITBenchRun.new(self.runs_directory, scenario)

    def add_run(self, scenario: int | None = None, run_id: uuid.UUID | None = None) -> ITBenchRun:
        """Create the directory of a run, with a new UUID unless *run_id* is given, and return the run."""
        run = self.run(run_id, scenario) if run_id is not None else self.new_run(scenario)
        run.directory.mkdir(parents=True, exist_ok=True)
        return run

    def runs(self) -> list[ITBenchRun]:
        """The runs that exist, ordered by id and then by scenario. A missing workspace yields none."""
        if not self.runs_directory.is_dir():
            return []
        found = []
        for run_path in sorted(self.runs_directory.iterdir()):
            try:
                run_id = uuid.UUID(run_path.name)
            except ValueError:
                continue
            if not run_path.is_dir():
                continue
            for scenario_path in sorted(run_path.iterdir()):
                is_scenario, scenario = self._scenario_from_name(scenario_path.name)
                if is_scenario and scenario_path.is_dir():
                    found.append(self.run(run_id, scenario))
        return found


repository = ITBenchRepository()
workspace = ITBenchWorkspace()
