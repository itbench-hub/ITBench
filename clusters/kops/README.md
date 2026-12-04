# kOps Cluster Setup

A quick start for creating ITBench clusters on [Amazon Web Services (AWS)](https://docs.aws.amazon.com/#products) with [kOps](https://kops.sigs.k8s.io/), like the [kind](../kind/README.md) and [minikube](../minikube/README.md) setups.

>[!NOTE]
>This is a quick start, not a general kOps wrapper. It supports AWS only. kOps can create clusters on other clouds, but ITBench does not test or support them here. For a more customizable experience, please consult the [kOps documentation](https://kops.sigs.k8s.io/getting_started/install/).

The `itbench-kops` command-line tool in [`src/itbench_kops`](./src/itbench_kops/) does the work. [mise](https://mise.jdx.dev/) installs the tools it needs and sets its settings, so you run everything through `mise run <task>` from the `clusters/kops` directory.

## What it does

- Creates one orchestrator cluster and any number of environment clusters in parallel.
- Checks that the account has room for them before anything is created, and stops with a clear message if it does not.
- Creates the S3 bucket that holds the kOps state, if it does not exist.
- Waits for each cluster to validate and exports an admin kubeconfig.
- Runs `itbench configure environment` on each environment cluster, which taints its sandbox worker nodes.
- Deletes clusters together with their VPCs.
- Tags every AWS resource with its owner, so account administrators can see whose it is.

## Required Software

All required tools are installed by [mise](https://mise.jdx.dev/). Please use our [kOps configuration](./mise.toml) to get the correct and tested versions.

You also need an AWS account and credentials that can create the resources described under [AWS permissions](#aws-permissions).

## Setup

All commands are run from the `clusters/kops` directory.

1. Install the tools:
```shell
cd clusters/kops
mise install
```

2. Choose a name for the S3 bucket that holds the kOps state, and put it in `.env.kops` in the `clusters/kops` directory. The file is ignored by git.
```shell
ITBENCH_CLUSTER_BUCKET=<bucket name>
```

>[!IMPORTANT]
>S3 bucket names need to be unique across all of AWS. We recommend following this naming convention in your organization to minimize the likelihood of encountering a duplicate bucket: `itbench-<your name>`. Of course, this schema is only required based on the needs of your organization.

3. Configure the AWS CLI:
```shell
mise run configure:aws
```

### Settings

Settings are environment variables. Put the ones you want to change in `.env.kops` next to the bucket name. `itbench-kops --help` lists them too.

| Variable | Meaning | Default |
| --- | --- | --- |
| `ITBENCH_CLUSTER_BUCKET` | Name of the S3 bucket that holds the kOps state | required |
| `ITBENCH_CLUSTER_NAME_PREFIX` | Prefix of every cluster name | `itbench-dev` |
| `ITBENCH_CLUSTER_ENVIRONMENTS` | Environment clusters in a stack | `4` |
| `ITBENCH_CLUSTER_PARALLELISM` | Clusters handled at the same time | `5` |
| `ITBENCH_CLUSTER_ZONE` | Availability zone | the first available zone of the region |
| `ITBENCH_CLUSTER_KUBERNETES_VERSION` | Kubernetes version | the version on the kOps stable channel |
| `AWS_REGION` | AWS region | the region `aws configure` is set to. If there is none, the command stops with an error |

The cluster names are `<prefix>-environment-1-aws.k8s.local` for a standalone environment, `<prefix>-orchestrator-aws.k8s.local` for a standalone orchestrator, and `<prefix>-stack-orchestrator-aws.k8s.local` and `<prefix>-stack-environment-<n>-aws.k8s.local` for a stack. A stack never shares a name with a standalone cluster, so the two can exist side by side.

>[!WARNING]
>`delete` and `export` act on the clusters that the current settings describe, not on whatever is in the state bucket. If you create a stack and then change `ITBENCH_CLUSTER_ENVIRONMENTS` or `ITBENCH_CLUSTER_NAME_PREFIX`, `destroy:stack:aws` does not see the clusters created with the old values, and they keep running and costing money. Use the same settings for `create`, `export` and `destroy`, and check with `mise run list:clusters:aws` that nothing is left.

## Cluster sizes

The sizes are fixed per role. Each role lists instance types in order of preference, and kOps launches the first one that is available (a [mixed instance policy](https://kops.sigs.k8s.io/instance_groups/#mixedinstancespolicy-aws-only)). The types in each list have the same vCPUs and memory, so a fallback only changes the instance generation, and a cluster can end up with a mix of them.

| Role | Control plane (1) | Workers | vCPUs |
| --- | --- | --- | --- |
| Environment | `m8i.xlarge`, `m7i.xlarge`, `m6i.xlarge` | 3 × `m8i.2xlarge`, `m7i.2xlarge`, `m6i.2xlarge` | 28 |
| Orchestrator | `m8i.large`, `m7i.large`, `m6i.large` | 2 × `t3a.large`, `t3.large` | 6 |

A stack with the default four environments therefore needs 118 vCPUs, and a standalone environment needs 28.

## Cluster management

There are two targets:

- **Single cluster**: one `environment` cluster, or one `orchestrator` cluster. For general development this is usually all you need.
- **Stack**: one `orchestrator` cluster and `ITBENCH_CLUSTER_ENVIRONMENTS` `environment` clusters. This is recommended for running several scenarios and trials at once. Scenarios are assigned to the environment clusters round-robin, so a stack does not need one cluster per scenario.

Every cluster gets its own VPC.

| Task | Does |
| --- | --- |
| `create:cluster:environment:aws` | Create one environment cluster |
| `create:cluster:orchestrator:aws` | Create one orchestrator cluster |
| `create:stack:aws` | Create one orchestrator and the environment clusters |
| `destroy:cluster:environment:aws` | Delete the standalone environment cluster |
| `destroy:cluster:orchestrator:aws` | Delete the standalone orchestrator cluster |
| `destroy:stack:aws` | Delete the stack |
| `export:cluster:environment:aws` | Export the standalone environment cluster's kubeconfig |
| `export:cluster:orchestrator:aws` | Export the standalone orchestrator cluster's kubeconfig |
| `export:stack:aws` | Export the stack's kubeconfigs |
| `list:clusters:aws` | List the clusters in the state bucket |
| `validate:cluster:aws <name>` | Validate a cluster by name |

Run them with `mise run <task>`.

### Creating clusters

```shell
mise run create:cluster:environment:aws
```
or, for a stack:
```shell
mise run create:stack:aws
```

Creation does this, in order:

1. Checks the account's quotas and stops, before anything is created, if they are short (see [AWS resource limits](#aws-resource-limits)).
2. Creates the state bucket if it does not exist.
3. For each cluster, in parallel: generates the manifest, stores it in the state bucket, builds the cluster and waits for it to validate.
4. Exports an admin kubeconfig for each cluster and prints its path.
5. Runs `itbench configure environment` against each environment cluster (not the orchestrator). It runs the ITBench CLI of the repository root through `mise exec`, so the root project gets its own Python and `uv`, and the first run builds its environment there.

Each log line starts with the name of its cluster, so the output of parallel clusters stays readable. A cluster takes about five to six minutes to build and validate.

To use a cluster from a terminal:
```shell
export KUBECONFIG=$(pwd)/kubeconfigs/<cluster name>
kubectl get nodes
```

The kubeconfigs are written to `clusters/kops/kubeconfigs/`, which is ignored by git. To point the SRE scenarios or [AWX](../../documentation/getting-started/awx.md) at a stack, export its kubeconfigs with `mise run export:stack:aws` and use the files in that directory.

>[!NOTE]
>The exported admin kubeconfigs expire after 18 hours. Export them again with the `export` task when they stop working.

### Running creation again

Creation is safe to repeat. A cluster that is already in the state bucket is not created again: it is updated with the configuration it was created with, validated, exported and configured. If a run fails or you interrupt it, fix the cause, such as raising a quota, and run the same task again.

>[!NOTE]
>Running creation again does not reconcile existing clusters with your current settings. Changing `ITBENCH_CLUSTER_KUBERNETES_VERSION` or a size does not change clusters that already exist. Delete them and create them again for that.

### Deleting clusters

```shell
mise run destroy:cluster:environment:aws
```
or:
```shell
mise run destroy:stack:aws
```

This deletes each cluster and its VPC and leaves the state bucket. Deleting a cluster that does not exist is not an error: the tool logs that there was nothing to delete.

If a delete fails, see [A delete that does not finish](#a-delete-that-does-not-finish).

## AWS resource limits

Before it creates anything, creation reads the account's quotas and what is in use, and logs one line for each:

```
Quota check: Running On-Demand Standard vCPUs: needs 28, 3460 available (quota 3460, 0 in use)
Quota check: VPCs: needs 1, 19 available (quota 25, 6 in use)
Quota check: Internet gateways: needs 1, 19 available (quota 25, 6 in use)
Quota check: Network Load Balancers: needs 1, 300 available (quota 300, 0 in use)
```

If any of them is short, it stops and lists what is missing. Nothing has been created at that point. Either [raise the quota](https://docs.aws.amazon.com/servicequotas/latest/userguide/request-quota-increase.html) or delete resources you do not need, then run the task again.

The check cannot see `InsufficientInstanceCapacity`, which is AWS running out of an instance type in the zone, or other people using the same room at the same moment. Clusters that already exist are not counted as needed, so running creation again after a partial run only checks for the clusters that are still missing.

## AWS permissions

The tool itself calls these APIs:

| Service | Calls |
| --- | --- |
| STS | `GetCallerIdentity` |
| EC2 | `DescribeAvailabilityZones`, `DescribeInstanceTypes`, `DescribeInstances`, `DescribeVpcs`, `DescribeInternetGateways`, `DescribeVpcEndpoints`, `DescribeSecurityGroups` |
| Service Quotas | `GetServiceQuota`, `GetAWSDefaultServiceQuota` |
| Elastic Load Balancing | `DescribeLoadBalancers` |
| S3 | `ListBucket` (`HeadBucket`) and `CreateBucket` |

On top of this, kOps needs permissions to create and delete the cluster resources: EC2, VPC, IAM, S3, Auto Scaling, load balancing, SQS and EventBridge. See the [kOps documentation](https://kops.sigs.k8s.io/getting_started/aws/#setup-iam-user) for what it lists.

## Troubleshooting

### Settings are ignored

Settings go in `.env.kops` in the `clusters/kops` directory, and tasks must be run from that directory. To see what mise passes to the tool:
```shell
mise env | grep ITBENCH_CLUSTER
```

### The S3 bucket

- `ITBENCH_CLUSTER_BUCKET is not set`: add it to `.env.kops`.
- `Access to S3 bucket ... was denied (403)`: the bucket exists but is not yours, or your credentials lack permission, or it is in another region. S3 bucket names are global, so choose another name.

### Cluster validation errors

Before use, a kOps cluster must pass validation. Creation does this and waits up to 20 minutes. If it fails, the creation task fails. You can check the cluster again at any time:
```shell
mise run validate:cluster:aws <cluster name>
```

>[!NOTE]
>Generally the validation results only need to be checked when creation reports a failure. After a failure, running the creation task again continues with the same clusters.

### A delete that does not finish

kOps removes only the resources it created. If something else put a resource in the cluster's VPC, the VPC cannot be deleted, and `kops delete cluster` retries until it gives up with `wait time exceeded during resources deletion`. The tool waits five minutes for this.

The known cause is [Amazon GuardDuty Runtime Monitoring](https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring.html), when it is enabled in the account. It adds a VPC endpoint, a network interface and a security group to the VPC of a cluster once its instances are running. All of them are tagged `GuardDutyManaged=true`. It does not happen in every account.

When the tool finds such resources in the cluster's VPC, it adds the commands to remove them to the error. Nothing is deleted for you, because the account may not be yours to change. They look like this:

```
Delete the endpoint:
    mise exec -- aws ec2 delete-vpc-endpoints --vpc-endpoint-ids <vpce-id>
Delete the security group. Until the endpoint is gone this fails, so retry it after about two minutes:
    mise exec -- aws ec2 delete-security-group --group-id <sg-id>
```

Run them, then run the same destroy task again. The second run finishes within a minute. Repeating a delete is safe.

If the error does not name resources like these, something else is in the way. Look at what remains in the VPC in the AWS console, or run kOps directly with more logging:
```shell
mise exec -- kops delete cluster --name <cluster name> --yes -v 2
```

### Interrupting a run

Pressing Ctrl-C stops the run and the `kops` commands it started. What was already created stays. Run the same task again to continue, or the matching `destroy` task to remove it.

## For account administrators

The tool does not clean up after anyone, so a forgotten cluster keeps costing money. It tags everything kOps creates with `itbench:owner` (the ARN of the identity that created it) and `itbench:name` (the cluster's name without the `-aws.k8s.local` suffix). Things an administrator can do, which need access that this project does not have:

- Give each person their own account or sandbox.
- Require the `itbench:owner` tag at creation, with a service control policy or an IAM condition.
- Run a scheduled cleaner that reads the tags.
- Set up [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) and Cost Anomaly Detection alerts.
- Lower the vCPU quota to limit how much one person can create.

## Development

The unit tests do not need AWS or kOps:
```shell
mise run test:unit:cli
```

A test that runs the real `kops` binary against a local state store (no AWS) checks that kOps still reports an empty state bucket the way the tool expects:
```shell
mise run test:integration:cli
```
