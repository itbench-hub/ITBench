#!/usr/bin/env python3
"""Collapse the upstream Bank of Anthos manifests into a Kustomize base.

Upstream ships ``kubernetes-manifests/`` as rendered output, so shared objects (the ``jwt-key``
Secret, the ``bank-of-anthos`` ServiceAccount, the config maps, the databases) are repeated across
files and sometimes within one file. Kustomize rejects two resources with the same identity, so
this writes one copy of each object into ``<destination>/`` together with a ``kustomization.yaml``.

It fails if two copies of the same object differ, rather than silently keeping one of them.

Usage: build_base.py SOURCE_DIRECTORY DESTINATION_DIRECTORY
"""

import sys

from pathlib import Path

import yaml


def main(source: Path, destination: Path) -> int:
    objects: dict[tuple[str, str, str], tuple[dict, str]] = {}
    conflicts: list[str] = []

    for path in sorted(source.glob("*.yaml")):
        for document in yaml.safe_load_all(path.read_text()):
            if not document:
                continue
            identity = (document["apiVersion"], document["kind"], document["metadata"]["name"])
            if identity not in objects:
                objects[identity] = (document, path.name)
            elif objects[identity][0] != document:
                conflicts.append(f"{identity[1]}/{identity[2]} differs between {objects[identity][1]} and {path.name}")

    if conflicts:
        print("\n".join(conflicts), file=sys.stderr)
        return 1

    destination.mkdir(parents=True, exist_ok=True)
    resources = []
    for (_, kind, name), (document, _) in sorted(objects.items(), key=lambda item: item[0][1:]):
        file_name = f"{kind.lower()}-{name}.yaml"
        (destination / file_name).write_text(yaml.safe_dump(document, sort_keys=False))
        resources.append(file_name)

    kustomization = {
        "apiVersion": "kustomize.config.k8s.io/v1beta1",
        "kind": "Kustomization",
        "resources": resources,
    }
    (destination / "kustomization.yaml").write_text(yaml.safe_dump(kustomization, sort_keys=False))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)

    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
