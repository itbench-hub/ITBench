# Scenarios

All benchmark scenarios available in ITBench.

| ID | Domains | Applications | Faults |
| -- | ------- | ------------ | ------ |
| 20 | sre | opentelemetry-demo | nonexistent-kubernetes-workload-container-image |
| 23 | sre | opentelemetry-demo | unsupported-architecture-kubernetes-workload-container-image |
| 30 | sre | opentelemetry-demo | modified-target-port-kubernetes-service |
| 31 | sre | opentelemetry-demo | ingress-port-blocking-network-policy |
| 33 | sre | opentelemetry-demo | nonexistent-kubernetes-workload-node, nonexistent-kubernetes-workload-node |
| 34 | sre | opentelemetry-demo | valkey-workload-changed-password |
| 37 | finops | opentelemetry-demo |  |
| 38 | finops | opentelemetry-demo | misconfigured-kubernetes-horizontal-pod-autoscaler, misconfigured-kubernetes-horizontal-pod-autoscaler, misconfigured-kubernetes-horizontal-pod-autoscaler |
| 39 | sre | opentelemetry-demo | cordoned-kubernetes-worker-node |
| 40 | sre | opentelemetry-demo | valkey-workload-out-of-memory |
| 42 | sre | opentelemetry-demo | priority-kubernetes-workload-priority-preemption |
| 43 | sre | opentelemetry-demo | failing-name-resolution-kubernetes-workload-dns-policy |
| 44 | sre | opentelemetry-demo | unschedulable-kubernetes-workload-pod-anti-affinity-rule |
| 45 | sre | opentelemetry-demo | hanging-kubernetes-workload-init-container |
| 46 | sre | opentelemetry-demo | insufficient-kubernetes-workload-container-resources |
| 49 | sre | opentelemetry-demo | misconfigured-kubernetes-workload-container-readiness-probe |
| 56 | sre | opentelemetry-demo | nonexistent-kubernetes-workload-container-image |
| 57 | sre | opentelemetry-demo | unsupported-architecture-kubernetes-workload-container-image |
| 58 | sre | opentelemetry-demo | scaled-to-zero-kubernetes-workload |
| 59 | sre | opentelemetry-demo | crashing-kubernetes-workload-init-container |
| 60 | sre | opentelemetry-demo | crashing-kubernetes-workload-init-container, unsupported-architecture-kubernetes-workload-container-image |
| 63 | sre | opentelemetry-demo | corrupted-kubernetes-secret-credentials |
| 64 | ciso | bank-of-anthos | missing-resource-limits-kyverno-policy |
| 65 | ciso | bank-of-anthos | historical-context-lacking-kyverno-policy |
| 102 | sre | opentelemetry-demo | insufficient-kubernetes-resource-quota |
| 105 | sre | opentelemetry-demo | invalid-kubernetes-workload-container-command |
| 114 | sre | opentelemetry-demo | deleted-kubernetes-service |
| 116 | sre | opentelemetry-demo | degraded-etcd-database-storage |
| 117 | sre | opentelemetry-demo | startup-connection-storm-kubernetes-workload |
| 118 | sre | bank-of-anthos | startup-connection-storm-kubernetes-workload |

## Usage

```bash
itbench deploy environment --scenario <id>
itbench list scenarios
```
