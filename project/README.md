# ITBench Ansible Project

This directory is the Ansible project that the `itbench` CLI drives through [ansible-runner](https://ansible.readthedocs.io/projects/runner/). It deploys the benchmark environment onto a Kubernetes or OpenShift cluster, injects faults, records telemetry, and schedules benchmark trials.

>[!IMPORTANT]
>Most users never run these playbooks directly. Unless otherwise stated in the [documentation](../documentation), please use the CLI over directly invoking the playbooks.

Variables shared by all roles (images, Helm releases, namespaces, FQDNs) live in [`inventory/group_vars/all/`](../inventory/group_vars/all/).

## Playbooks

| Playbook | Runs against | Roles (in order) | CLI commands |
|---|---|---|---|
| [`manage_environment.yaml`](manage_environment.yaml) | the environment cluster | `cluster`, then `tools`, `applications`, `agents`, `recorders` | `deploy environment`, `undeploy environment`, `export records`, `generate bundle` |
| [`execute_injection.yaml`](execute_injection.yaml) | the environment cluster | `faults` | `inject faults` |
| [`remove_faults.yaml`](remove_faults.yaml) | the environment cluster | `faults` | `remove faults` |
| [`execute_waiter.yaml`](execute_waiter.yaml) | the environment cluster | `waiters` | `inject faults` |
| [`manage_orchestrator.yaml`](manage_orchestrator.yaml) | the orchestrator cluster | `cluster`, then `argo` | `deploy orchestrator`, `configure orchestrator`, `schedule benchmark`, `undeploy orchestrator` |

Each role in `manage_environment.yaml` is switched on by an extra variable, so one playbook serves every command:

| Role | Enabled by |
|---|---|
| `tools` | `environment_tool_management_enabled` |
| `applications` | `environment_application_management_enabled` |
| `agents` | `environment_agent_management_enabled` |
| `recorders` | `environment_recorder_management_enabled` |

Helm is resolved with `mise which helm`, so the playbooks expect to run inside the repository's `mise` environment.

## Roles

| Role | What it does | Tags |
|---|---|---|
| `cluster` | Detects the platform (`kubernetes` or `openshift`) and provider, and checks the minimum server version. Sets `cluster_platform` and `cluster_provider`. | `always` |
| `tools` | Infrastructure: Gateway controller, cert-manager, Prometheus, ClickHouse, OpenTelemetry, OpenCost, Kyverno, Istio, and the Jaeger and Prometheus MCP servers. Groups are gated by `tools_governance_enabled`, `tools_observability_enabled` and `tools_service_mesh_enabled`. | `install`, `uninstall` |
| `applications` | The demo applications (Bank of Anthos, Microservices Demo, OpenTelemetry Demo), each with its own collector and alert rules. | `install`, `uninstall` |
| `agents` | What an AI agent is given: an MCP Gateway with TLS, read-only (diagnosis) and optional write (remediation) RBAC, admission policies and network policies. `generate` writes the MCP endpoints and a token for each agent to the artifacts of the trial. | `install`, `generate`, `uninstall` |
| `recorders` | Collects the Kubernetes topology and, at the end of a run, exports ClickHouse and Prometheus records to S3 or a local directory. | `install`, `export`, `uninstall` |
| `faults` | Injects and removes faults. See [Faults and waiters](#faults-and-waiters). | `inject_faults`, `remove_faults` |
| `waiters` | Waits before or after injection (for example for a rollout, or a pause). Runs one waiter for each playbook run. | none |
| `argo` | Argo Workflows, its Gateway, the environment kubeconfig Secrets, the `itbench-scenario-execution` WorkflowTemplate, and scheduling of trials. | `install`, `configure`, `schedule`, `uninstall` |

## Lifecycle

```mermaid
flowchart LR
    deploy["deploy environment<br/>tools, applications, agents, recorders"] --> inject["inject faults"]
    inject --> wait["agent works on the cluster"]
    wait --> export["export records"]
    export --> remove["remove faults"]
    remove --> undeploy["undeploy environment"]
```

Undeploy runs in the reverse order of deploy: applications, agents, recorders, then tools. Agents are deployed after applications because they snapshot the application namespaces (RoleBindings, network policies and the image allowlist).

The Argo `itbench-scenario-execution` WorkflowTemplate runs this same sequence through the CLI against one registered environment cluster, so a benchmark trial is not a separate code path.

## Workspace

Everything a trial writes goes under `$HOME/.itbench/`. The commands that manage the orchestrator cluster have no trial, so their output goes to `orchestrator/`:

```text
~/.itbench/
├── passwords/ansible-vault                  # Ansible vault password
├── orchestrator/.ansible/invocations/<id>/  # ansible-runner output of deploy, configure, schedule and undeploy orchestrator
└── runs/<run>/<scenario>/<trial>/
    ├── .ansible/                            # ansible-runner output and generated passwords (never synced to S3)
    ├── artifacts/                           # what the agent runner is given, written by generate bundle
    │   ├── mcp-token                        # bearer token of the MCP servers
    │   ├── mcp.json                         # MCP endpoints and CA certificate
    │   ├── agent-<mission>-token            # token of an agent ServiceAccount, one for each agent
    │   ├── topology-salt                    # salt of the Kubernetes topology collector
    │   └── bundle.json                      # all of the above, with a kubeconfig for each agent
    ├── <group>-fault/                       # injection record, written by inject faults and its playbooks
    ├── recording.json                       # start of the recording window, written by the recorders install
    ├── <recorder volume name>/              # written by the recorders export
    └── ground-truth.yaml                    # written by generate ground-truth
```

Three keys pick the directory. Every command that works on a trial takes them as options or environment variables:

| Option | Environment variable | Default |
|---|---|---|
| `--run` | `ITBENCH_RUN_ID` | the nil UUID, `00000000-0000-0000-0000-000000000000` |
| `--scenario` | `ITBENCH_SCENARIO` | `0`, which is no scenario of the library |
| `--trial` | `ITBENCH_TRIAL` | `1` |

A run is one scenario over one or more trials. `schedule benchmark` creates a run ID (or takes `--run`) and every Argo step receives the three keys through the environment, with the workflow volume mounted at `/home/itbench/.itbench`. `inject faults` requires `--scenario`.

Building a run or trial in Python (`itbench.run.ITBenchRun`, `ITBenchTrial`) never creates directories. The playbooks create them. The ClickHouse and Bank of Anthos secrets are generated once per trial by the `password` lookup and stored in `.ansible`, and the MCP token and topology salt in `artifacts`, so a redeploy of the same trial reuses them. A finished trial is not redeployed, so the workflow does not sync `.ansible` to S3. Inside Ansible the directories are `itbench_trial_workspace_directory.records`, `.passwords` and `.artifacts`. The CLI passes them as an extra variable, so a direct `ansible-playbook` run must pass `itbench_trial_workspace_directory` itself.

## Faults and waiters

`inject faults` runs each fault group of a scenario in order: its pre-injection waiters, its injections, then its post-injection waiters. The groups run side by side.

Each waiter is a playbook run of its own, `execute_waiter.yaml`, which takes the waiter as `waiters_task` and the directory of its record as `waiters_record_directory`. The CLI writes `metadata.json`, `0-status.json`, `1-status.json` and the `summary.json` of the phase of a waiter, and the playbook writes the `<n>-entry.json` files. A waiter that fails stops its group. Ctrl-C cancels the run of the waiter and leaves its record `started`.

Each injection is a playbook run of its own, `execute_injection.yaml`, which takes the injection as `faults_injection_task` and the directory of its record as `faults_record_directory`. `remove faults` runs `remove_faults.yaml`.

Dispatch is by file name. A task with `id: nonexistent-kubernetes-workload-container-image` runs
`roles/faults/tasks/inject_nonexistent_kubernetes_workload_container_image.yaml` (dashes become underscores). A waiter runs `roles/waiters/tasks/wait_<id>.yaml` the same way.

To add a fault, follow [Developing Faults](../documentation/developer/faults.md). Faults that only touch the application namespace need no removal task, because undeploy deletes the namespace. Faults that change cluster-wide objects must be reversed in [`remove.yaml`](roles/faults/tasks/remove.yaml).

## Conventions

- Every task file is named `<verb>[_<thing>].yaml`; each role's `main.yaml` only imports `install`, `uninstall` and similar entry points under tags.
- Every object the project creates carries `itbench.io/ansible-role` (the role that owns it) and `itbench.io/layer`. Uninstall tasks delete by these labels, so a new object must have them or it will survive undeploy.
- Namespace labels select behavior:

| Label | Meaning |
|---|---|
| `itbench.io/inject=true` | Faults may be injected and agents may write here. |
| `itbench.io/record=true` | The recorders collect from here. |
| `itbench.io/monitor=true` | Prometheus scrapes here. |
| `itbench.io/gateway-access=shared` | Routes from this namespace may attach to the Gateways. |
| `itbench.io/protected=true` (on a NetworkPolicy) | Agents may not change or delete it. |

- Platform differences are handled inside tasks with `when: <role>_cluster.platform == ...`, where `<role>_cluster` is passed in by the playbook (`tools_cluster`, `applications_cluster`, `agents_cluster`, `recorders_cluster`, `argo_cluster`).
- Secrets are created with `no_log: true`.

## Running a playbook directly

Use the CLI where you can. To run a playbook by hand, pass the same variables and tags the CLI does, for example:

```shell
ansible-playbook -i inventory project/manage_environment.yaml \
  --tags install \
  -e environment_tool_management_enabled=true \
  -e tools_observability_enabled=true
```

`K8S_AUTH_KUBECONFIG` must point at the target cluster.
