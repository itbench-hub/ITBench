#!/usr/bin/env python3
"""Write a short-lived token of a ServiceAccount to a file that only its owner can read.

The kubeconfig is the file named by ``K8S_AUTH_KUBECONFIG``, as for the Ansible Kubernetes modules, or the default
kubeconfig when it is not set. The token is requested from the API server and written to OUTPUT_FILE, which is
replaced if it exists. Nothing is written when the request fails, and the token is never printed.

Usage: generate_token.py NAME NAMESPACE MINUTES OUTPUT_FILE
"""

import os
import sys

from pathlib import Path

from kubernetes import client, config  # type: ignore[import-untyped]
from kubernetes.client.exceptions import ApiException  # type: ignore[import-untyped]


def main(name: str, namespace: str, minutes: int, output: Path) -> int:
    core_api = client.CoreV1Api(config.new_client_from_config(config_file=os.environ.get("K8S_AUTH_KUBECONFIG")))

    try:
        token_request = core_api.create_namespaced_service_account_token(
            name,
            namespace,
            client.AuthenticationV1TokenRequest(spec=client.V1TokenRequestSpec(expiration_seconds=minutes * 60)),
        )
    except ApiException as exc:
        print(f"Could not create a token for ServiceAccount '{namespace}/{name}': {exc.reason}", file=sys.stderr)
        return 1

    output.write_text(token_request.status.token, encoding="utf-8")
    output.chmod(0o600)

    return 0


if __name__ == "__main__":
    if len(sys.argv) != 5 or not sys.argv[3].isdigit():
        print(__doc__, file=sys.stderr)
        sys.exit(2)

    sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3]), Path(sys.argv[4])))
