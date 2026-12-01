#!/usr/bin/env bash
# Every LoadBalancer Service must receive its own external IP from the Minikube tunnel.
#
# Needs the Minikube tunnel running next to the cluster (`mise run open:cluster:environment:tunnel`) and KUBECONFIG set.
# It does not need the tools stack.
set -euo pipefail

namespaces=(lb-test-one lb-test-two)
timeout=300s

cleanup() {
  kubectl delete namespace "${namespaces[@]}" --ignore-not-found --wait=false
}
trap cleanup EXIT

for namespace in "${namespaces[@]}"; do
  kubectl create namespace "$namespace"
  kubectl --namespace "$namespace" create service loadbalancer service --tcp=80:8080
done

ips=()
for namespace in "${namespaces[@]}"; do
  if ! kubectl --namespace "$namespace" wait service/service --timeout="$timeout" \
    --for=jsonpath='{.status.loadBalancer.ingress[0].ip}'; then
    echo "Service 'service' in '$namespace' did not receive an external IP within $timeout. Is the Minikube tunnel running?" >&2
    exit 1
  fi
  ips+=("$(kubectl --namespace "$namespace" get service service --output jsonpath='{.status.loadBalancer.ingress[0].ip}')")
done

echo "External IPs: ${ips[*]}"

if [[ "$(printf '%s\n' "${ips[@]}" | sort -u | wc -l)" -ne "${#ips[@]}" ]]; then
  echo "Services received the same external IP (${ips[*]}). The Minikube tunnel must assign a unique IP per LoadBalancer service." >&2
  exit 1
fi
