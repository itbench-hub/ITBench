"""Filesystem locations of the ITBench repository.

:class:`ITBenchRepository` (:data:`repository`) describes the repository: the ``library/`` directory (faults,
applications, scenarios) and the Ansible project live at the root of the repository rather than inside the Python
package. It also adds the files of new library entries. What a run produces is kept elsewhere, see
:mod:`itbench.workspace`.
"""

import os

from pathlib import Path


class ITBenchRepository:
    """Locations of the repository-level files that the CLI reads and writes.

    The repository root is resolved on every access, in this order:

    1. The explicit *root* passed to the constructor.
    2. The ``ITBENCH_REPOSITORY_PATH`` environment variable.
    3. The directory containing ``src/``, which is where the package lives in the repository and in the Docker image.

    The library always lives in ``<root>/library``.
    """

    ENVIRONMENT_VARIABLE_REPOSITORY_PATH = "ITBENCH_REPOSITORY_PATH"

    def __init__(self, root: Path | None = None) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        """Root of the repository."""
        if self._root is not None:
            return self._root
        override = os.environ.get(self.ENVIRONMENT_VARIABLE_REPOSITORY_PATH)
        if override:
            return Path(override).expanduser().resolve()
        return Path(__file__).resolve().parents[2]

    @property
    def ansible_config(self) -> Path:
        """The ``ansible.cfg`` file."""
        return self.root / "ansible.cfg"

    @property
    def library(self) -> Path:
        """Root of the library: ``<root>/library``."""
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

    def group_vars_file(self, group: str, name: str) -> Path:
        """The group variables file ``<group_vars>/<group>/<name>.yaml``. It may not exist."""
        return self.group_vars / group / f"{name}.yaml"

    def write_group_vars(self, group: str, name: str, content: str) -> Path:
        """Write *content* to ``<group_vars>/<group>/<name>.yaml`` and return the path."""
        path = self.group_vars_file(group, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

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


repository = ITBenchRepository()
