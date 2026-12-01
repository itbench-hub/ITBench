#!/usr/bin/env bash
# Approve the kubelet serving certificate requests of a Kind cluster.
#
# The Kind configs set `serverTLSBootstrap: true`, so every kubelet asks for its serving certificate with a
# CertificateSigningRequest that nothing signs automatically. Without an approval, metrics-server and Prometheus
# cannot scrape the kubelets over TLS. The requests are filed shortly after a node joins, so this waits until
# every node has an approved request instead of approving once.
#
# Usage: approve-kubelet-csrs.sh <kubeconfig> [timeout in seconds, default 120]
set -euo pipefail

export KUBECONFIG="${1:?Usage: $0 <kubeconfig> [timeout]}"
deadline=$((SECONDS + ${2:-120}))
signer=kubernetes.io/kubelet-serving

while true; do
  # One line per kubelet serving request: "<name> <username> <condition types>". A request nobody has handled yet has
  # no condition types, so its line has two fields. The API server can still be settling, so failures only mean "none yet".
  csrs=$(kubectl get csr --output jsonpath='{range .items[?(@.spec.signerName=="'"$signer"'")]}{.metadata.name} {.spec.username} {.status.conditions[*].type}{"\n"}{end}' || true)

  while read -r name _; do
    kubectl certificate approve "$name" || true
  done < <(awk 'NF == 2 {print $1}' <<<"$csrs")

  node_names=$(kubectl get nodes --output name || true)
  nodes=$(awk 'NF {n++} END {print n + 0}' <<<"$node_names")
  approved=$(awk '$3 == "Approved" {print $2}' <<<"$csrs" | sort -u | awk 'END {print NR}')

  if ((nodes > 0 && approved >= nodes)); then
    echo "Approved the kubelet serving certificates of $approved node(s)."
    exit 0
  fi

  if ((SECONDS >= deadline)); then
    echo "Timed out: $approved of $nodes node(s) have an approved kubelet serving certificate." >&2
    exit 1
  fi

  sleep 2
done
