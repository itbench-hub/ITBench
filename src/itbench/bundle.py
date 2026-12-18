"""The agent bundle: what an agent runner needs to reach the MCP servers and the cluster of one trial.

The ``agents`` role writes the pieces into the ``artifacts`` directory of the trial: ``mcp.json`` with the endpoints and
the CA certificate, and the token of each agent ServiceAccount that exists. :class:`ITBenchAgentBundle` joins them into
``bundle.json``, next to them, and gives each agent a kubeconfig of its own. It does not talk to the cluster, and
building one does not touch the disk.
"""

import base64
import json

from pathlib import Path
from typing import Any

import yaml

from itbench.workspace import ITBenchTrialWorkspace


class ITBenchAgentBundleError(RuntimeError):
    """Raised when an agent bundle cannot be generated."""


class ITBenchAgentBundle:
    """The ``bundle.json`` of one trial, and the files it is made of.

    The JSON document has this shape. A server that is not installed, and an agent that was not deployed, are null::

        {
          "mcp_servers": {"jaeger": <string or null>, "opencost": <string or null>, "prometheus": <string or null>},
          "mcp_certificate": <string>,
          "kubeconfigs": {"diagnosis": <object or null>, "remediation": <object or null>}
        }
    """

    BUNDLE_FILE = "bundle.json"
    MCP_FILE = "mcp.json"
    SERVERS = ("jaeger", "opencost", "prometheus")
    TOKEN_FILES = (("diagnosis", "agent-diagnosis-token"), ("remediation", "agent-remediation-token"))

    def __init__(self, trial_workspace: ITBenchTrialWorkspace) -> None:
        self._trial_workspace = trial_workspace

    @staticmethod
    def _cluster_entry(kubeconfig: Path) -> dict[str, Any]:
        """The cluster of the current context of *kubeconfig*, with its CA certificate inlined."""
        data = yaml.safe_load(kubeconfig.read_text(encoding="utf-8")) or {}
        context = next(
            (c["context"] for c in data.get("contexts", []) if c["name"] == data.get("current-context")), None
        )
        if context is None:
            raise ITBenchAgentBundleError(f"Kubeconfig '{kubeconfig}' has no current context.")
        entry = next((c["cluster"] for c in data.get("clusters", []) if c["name"] == context["cluster"]), None)
        if entry is None:
            raise ITBenchAgentBundleError(f"Kubeconfig '{kubeconfig}' has no cluster '{context['cluster']}'.")

        cluster = dict(entry)
        authority = cluster.pop("certificate-authority", None)
        if authority:
            authority_path = kubeconfig.parent / Path(authority).expanduser()
            cluster["certificate-authority-data"] = base64.b64encode(authority_path.read_bytes()).decode()
        return cluster

    @staticmethod
    def _kubeconfig(cluster: dict[str, Any], mission: str, token: str) -> dict[str, Any]:
        name = f"itbench-{mission}"
        return {
            "apiVersion": "v1",
            "kind": "Config",
            "clusters": [{"name": "itbench", "cluster": cluster}],
            "users": [{"name": name, "user": {"token": token}}],
            "contexts": [{"name": name, "context": {"cluster": "itbench", "user": name}}],
            "current-context": name,
        }

    @property
    def path(self) -> Path:
        """The file the bundle is written to. It may not exist."""
        return self._trial_workspace.artifacts_directory / self.BUNDLE_FILE

    def generate(self, kubeconfig: str | Path) -> Path:
        """Write the bundle and return its path. The file is readable by its owner only.

        Args:
            kubeconfig: The kubeconfig of the cluster. The agents get its server and CA certificate, but not its
                credentials.

        Raises:
            ITBenchAgentBundleError: If ``mcp.json`` is missing, or *kubeconfig* has no current context or cluster.
        """
        mcp = self._read_mcp()
        cluster = self._cluster_entry(Path(kubeconfig).expanduser())
        document = {
            "mcp_servers": {
                name: mcp["servers"][name]["endpoint"] if mcp["servers"][name]["enabled"] else None
                for name in self.SERVERS
            },
            "mcp_certificate": mcp["certificateAuthority"]["certificate"],
            "kubeconfigs": self._kubeconfigs(cluster),
        }
        self._write(document)
        return self.path

    def _read_mcp(self) -> dict[str, Any]:
        """The ``mcp`` object of ``mcp.json``."""
        mcp_path = self._trial_workspace.artifacts_directory / self.MCP_FILE
        if not mcp_path.is_file():
            raise ITBenchAgentBundleError(
                f"'{mcp_path}' does not exist. Run `itbench deploy environment` for this trial first."
            )
        return json.loads(mcp_path.read_text(encoding="utf-8"))["mcp"]

    def _kubeconfigs(self, cluster: dict[str, Any]) -> dict[str, dict[str, Any] | None]:
        """The kubeconfig of each agent whose token exists, and null for the others."""
        kubeconfigs: dict[str, dict[str, Any] | None] = {}
        for mission, file_name in self.TOKEN_FILES:
            token_path = self._trial_workspace.artifacts_directory / file_name
            kubeconfigs[mission] = (
                self._kubeconfig(cluster, mission, token_path.read_text(encoding="utf-8").strip())
                if token_path.is_file()
                else None
            )
        return kubeconfigs

    def _write(self, document: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        self.path.chmod(0o600)
