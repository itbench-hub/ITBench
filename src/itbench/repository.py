"""Filesystem locations of the ITBench repository.

:class:`ITBenchRepository` (:data:`repository`) describes the repository: the ``library/`` directory (faults,
applications, scenarios) and the Ansible project live at the root of the repository rather than inside the Python
package. It also adds the files of new library entries. What a run produces is kept elsewhere, see
:mod:`itbench.workspace`.
"""

import os

from pathlib import Path
from typing import Any

import yaml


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

    @staticmethod
    def _write(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    @staticmethod
    def _read_defaults(directory: Path) -> dict[str, Any]:
        """Merge the YAML files in *directory*, in name order. A later file overrides an earlier one."""
        defaults: dict[str, Any] = {}
        for path in sorted(directory.glob("*.yaml")):
            defaults.update(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        return defaults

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
    def targets(self) -> Path:
        """Directory containing the targets of the applications."""
        return self.library / "targets"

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

    def read_group_vars(self, group: str, name: str) -> dict[str, Any]:
        """The variables in ``<group_vars>/<group>/<name>.yaml``. A missing or empty file yields an empty mapping."""
        path = self.group_vars_file(group, name)
        if not path.is_file():
            return {}
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    def read_tools_defaults(self) -> dict[str, Any]:
        """The merged default variables of the ``tools`` role. A missing directory yields an empty mapping."""
        return self._read_defaults(self.tools_defaults)

    def read_applications_defaults(self) -> dict[str, Any]:
        """The merged default variables of the ``applications`` role. A missing directory yields an empty mapping."""
        return self._read_defaults(self.applications_defaults)

    def write_group_vars(self, group: str, name: str, content: str) -> Path:
        """Write *content* to ``<group_vars>/<group>/<name>.yaml`` and return the path."""
        path = self.group_vars_file(group, name)
        self._write(path, content)
        return path

    def fault_task_file(self, fault_id: str) -> Path:
        """The ``faults`` role task that injects a fault. It may not exist."""
        return self.faults_role_tasks / f"inject_{fault_id.replace('-', '_')}.yaml"

    def add_fault_task(self, fault_id: str, content: str) -> Path:
        """Write *content* as the injection task of a fault. An existing task is kept, because it gets edited."""
        path = self.fault_task_file(fault_id)
        if not path.exists():
            self._write(path, content)
        return path


repository = ITBenchRepository()
