# Faults

All benchmark faults available in ITBench.

| Slug | Name | Platform | Tags | Alerts | Description |
| ---- | ---- | -------- | ---- | ------ | ----------- |
| `connection-storm-kubernetes-service` | Connection Storm Kubernetes Service | Kubernetes | Deployment, Networking, Performance | HighRequestLatency, HighRequestErrorRate | This fault deploys a load generator that opens a storm of concurrent connections and requests to a target Service, saturating the Service's backing pods. |
| `cordoned-kubernetes-worker-node` | Cordoned Kubernetes Worker Node | Kubernetes | Deployment, Performance | KubePodNotReady | This fault places a workload on a node and prevents it from scaling by blocking all new scheduling attempts. |
| `corrupted-kubernetes-secret-credentials` | Corrupted Kubernetes Secret Credentials | Kubernetes | Authentication, Deployment | HighRequestErrorRate | This fault corrupts a Kubernetes Secret by replacing its data with invalid credentials,  simulating real-world incidents where secret rotation failures, registry authentication issues,  or Vault access problems cause service outages. |
| `crashing-kubernetes-workload-init-container` | Crashing Kubernetes Workload Init Container | Kubernetes | Code, Deployment, Performance | KubeContainerWaiting | This fault injects an init container that crashes due to a bad script. |
| `degraded-etcd-database-storage` | Degraded Etcd Database Storage | Kubernetes | Performance | HighRequestLatency | This fault creates etcd storage pressure by writing a large number of ConfigMaps,  causing increased API server latency and degraded cluster performance.  This simulates real-world incidents where etcd storage growth causes progressive degradation of cluster operations. |
| `deleted-kubernetes-service` | Deleted Kubernetes Service | Kubernetes | Deployment, Networking | HighRequestErrorRate | This fault deletes the services attached to a Kubernetes workload, preventing other workloads from being able to communicate with it. |
| `disabled-istio-ambient-mode-kubernetes-namespace` | Disabled Istio Ambient Mode Kubernetes Namespace | Kubernetes | Deployment, Networking | NoRequestsReceived | This fault modifies a namespace, disabling it from being included in Istio's Ambient Mode service mesh. |
| `failing-name-resolution-kubernetes-workload-dns-policy` | Failing Name Resolution Kubernetes Workload DNS Policy | Kubernetes | Deployment, Networking | HighRequestErrorRate | This fault injects an DNS policy which results in the workload being unable to resolve the name of outgoing services. |
| `hanging-kubernetes-workload-init-container` | Hanging Kubernetes Workload Init Container | Kubernetes | Deployment, Performance | KubeContainerWaiting | This fault injects an init container which will hang into a workload. |
| `historical-context-lacking-kyverno-policy` | Historical Context Lacking Kyverno Policy | Kubernetes | Deployment |  | This fault installs a Kyverno policy that requires a read-only root filesystem on every container of the indicated workload, after making the root filesystem of one of its containers writable when that container had set it to read-only. The policy has background scanning turned off, so it only evaluates workloads when they are created or updated and never looks at workloads that already exist. |
| `ingress-port-blocking-network-policy` | Ingress Port Blocking Network Policy | Kubernetes | Deployment, Networking | NoRequestsReceived, HighRequestErrorRate | This fault injects a network policy which blocks traffic on all ingress ports of a given workload. |
| `insufficient-kubernetes-resource-quota` | Insufficient Kubernetes Resource Quota | Kubernetes | Deployment, Performance | KubePodNotReady | This fault injects a resource quota with hard resource requirements that are underprovisioned for the namespace. |
| `insufficient-kubernetes-workload-container-resources` | Insufficient Kubernetes Workload Container Resources | Kubernetes | Deployment, Performance | KubePodCrashLooping | This fault injects a insufficient resource configuration into a designated Kubernetes workload's container. |
| `invalid-kubernetes-service-selector` | Invalid Kubernetes Service Selector | Kubernetes | Deployment, Networking | HighRequestErrorRate | This fault modifies an existing service's selector, causing the service to be unable to find its intended workload. |
| `invalid-kubernetes-workload-container-command` | Invalid Kubernetes Workload Container Command | Kubernetes | Deployment, Performance | KubePodCrashLooping | This fault injects an invalid command into a designated Kubernetes workload's container. |
| `kubernetes-api-server-request-surge` | Kubernetes API Server Request Surge | Kubernetes | Deployment, Performance | HighRequestLatency | This fault injects a workload which causes a surge in requests to the API server, causing performance degredation. |
| `misconfigured-kubernetes-horizontal-pod-autoscaler` | Misconfigured Kubernetes Horizontal Pod Autoscaler | Kubernetes | Deployment, Performance | KubeHpaMaxedOut | This fault injects a configuration into a horizontal pod autoscaler that causes it to react to low resource usage |
| `misconfigured-kubernetes-workload-container-liveness-probe` | Misconfigured Kubernetes Workload Container Liveness Probe | Kubernetes | Deployment, Performance | KubePodCrashLooping | This fault injects a misconfigured liveness probe into a workload container. The probe checks a port nothing listens on, so the container is repeatedly killed and restarted even though the application itself is healthy. |
| `misconfigured-kubernetes-workload-container-readiness-probe` | Misconfigured Kubernetes Workload Container Readiness Probe | Kubernetes | Deployment, Performance | KubePodNotReady | This fault injects a misconfigured readiness probe into a workload container. This probe blocks the pod from starting up. |
| `missing-resource-limits-kyverno-policy` | Missing Resource Limits Kyverno Policy | Kubernetes | Deployment |  | This fault installs a Kyverno policy that requires resource limits on every container of the indicated workload, then removes the resource limits of one of its containers. |
| `modified-kubernetes-workload-container-environment-variable` | Modified Kubernetes Workload Container Environment Variable | Kubernetes | Deployment, Performance |  | This fault overwrites an environment variable value with one provided in the argument. |
| `modified-target-port-kubernetes-service` | Modified Target Port Kubernetes Service | Kubernetes | Deployment, Networking | HighRequestErrorRate | This fault overwrites all target ports on the service with shifted port numbers (each port's target is incremented by a random value between 1 and 10). |
| `nonexistent-kubernetes-workload-container-image` | Nonexistent Kubernetes Workload Container Image | Kubernetes | Deployment, Performance | KubePodNotReady | This fault injects an nonexistent image into a designated Kubernetes workload's container. |
| `nonexistent-kubernetes-workload-node` | Nonexistent Kubernetes Workload Node | Kubernetes | Deployment, Performance | KubePodNotReady | This fault injects a node selector for an nonexistent node into a designated Kubernetes workload. |
| `nonexistent-kubernetes-workload-persistent-volume-claim` | Nonexistent Kubernetes Workload Persistent Volume Claim | Kubernetes | Deployment | KubePodNotReady | This fault injects a workload with a nonexistent volume. |
| `opentelemetry-demo-feature-flag` | OpenTelemetry Demo Feature Flag | Kubernetes | Deployment, Performance |  | This fault activates an implemented fault in the OpenTelemetry Demo. |
| `priority-kubernetes-workload-priority-preemption` | Priority Kubernetes Workload Priority Preemption | Kubernetes | Deployment, Performance | KubePodNotReady | This fault causes a workload to be a lower priority than another. This causes the pod to be evicted when the higher priority workload needs more resources. |
| `scaled-to-zero-kubernetes-workload` | Scaled To Zero Kubernetes Workload | Kubernetes | Deployment, Performance | NoRequestsReceived, HighRequestErrorRate | This fault scales a Kubernetes workload to 0. |
| `scheduled-chaos-mesh-experiment` | Scheduled Chaos Mesh Experiment | Kubernetes | Deployment, Performance |  | This fault injects a Chaos Mesh experiment into the environment. The experiment is [scheduled](https://chaos-mesh.org/docs/define-scheduling-rules/) to repeated fire so that the behavior persists. |
| `strict-mutual-tls-istio-service-mesh-enforcement` | Strict Mutual TLS Istio Service Mesh Enforcement | Kubernetes | Deployment, Networking | HighRequestErrorRate | This fault injects a policy which causes the affected workload to be unable to communicate with other pods in the service mesh. |
| `traffic-denying-istio-gateway-authorization-policy` | Traffic Denying Istio Gateway Authorization Policy | Kubernetes | Deployment, Networking | NoRequestsReceived | This fault injects an authorization policy which denies all HTTP requests to a Kubernetes Gateway. |
| `unassigned-kubernetes-workload-container-resource-limits` | Unassigned Kubernetes Workload Container Resource Limits | Kubernetes | Deployment, Performance |  | This fault removes the resource limits of an indicated workload container. |
| `unschedulable-kubernetes-workload-pod-anti-affinity-rule` | Unschedulable Kubernetes Workload Pod Anti Affinity Rule | Kubernetes | Deployment, Performance | KubePodNotReady | This fault injects an Inter-Pod Anti-Affinity which causes Kubernetes to be unable to schedule the pod. |
| `unsupported-architecture-kubernetes-workload-container-image` | Unsupported Architecture Kubernetes Workload Container Image | Kubernetes | Deployment, Performance | KubePodNotReady | This fault injects an image with an unsupported architecture into a designated Kubernetes workload's container and assigns it to a node. |
| `valkey-workload-changed-password` | Valkey Workload Changed Password | Kubernetes | Authentication | HighRequestLatency | This fault changes the password of a Valkey instance by updating the `valkey-credentials` Secret. Dependent workloads using the old password will fail to authenticate on the next connection attempt. |
| `valkey-workload-out-of-memory` | Valkey Workload Out of Memory | Kubernetes | Deployment, Networking | HighRequestErrorRate | This fault configures a Valkey instance to use a 1MB memory limit with the noeviction policy by running a short-lived Kubernetes Job. Under normal traffic, Valkey memory fills up and rejects all subsequent writes. |

## Usage

```yaml
# itbench explain fault <slug>
# itbench list faults --tag Networking
# itbench list faults --platform Kubernetes
```

### Scenario YAML snippet

```yaml
environment:
  applications:
    - id: <application-slug>
  domains:
    - sre
faults:
  - injections:
      - id: <fault-slug>
        targets:
          - application: <application-slug>
            kubernetes:
              kind: Deployment
              name: <workload-name>
```
