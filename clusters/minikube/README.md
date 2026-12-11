# Minikube Cluster Setup

[Minikube](https://minikube.sigs.k8s.io/) is tool which uses [Docker](https://www.docker.com/) containers to create a [Kubernetes](https://kubernetes.io/) cluster on a local machine.

## Required Software

- [mise](https://mise.jdx.dev/)
- [Minikube](https://minikube.sigs.k8s.io/)
- [Podman](https://podman.io/) or [Docker](https://www.docker.com/)

>[!NOTE]
>Generally, there are minimal differences between using Podman or Docker for Minikube. For simplicity, only instructions for Podman have been provided. However, if one wants to use Docker, the instructions for downloading it are provided [here](https://docs.docker.com/get-started/get-docker/).

>[!IMPORTANT]
>If using a Minikube cluster for SRE scenarios, please ensure that the machine has the necessary [hardware requirements](../../documentation/getting-started/awx.md#requirements).

## Installation

>[!NOTE]
>Minikube and uv are installed and managed by mise. Run the following commands from the `clusters/minikube` directory to install them. Neither tool needs to be installed independently of this process.
>```shell
>cd clusters/minikube
>mise install
>```
>
>All `mise` commands below are run from the `clusters/minikube` directory.

### MacOS ([Homebrew](https://brew.sh/))

1. Download the following packages
```shell
brew install mise
brew install podman
```

2. Download the following packages **(optional)**
```shell
brew install --cask podman-desktop
```

### RHEL

1. Download the following packages
```shell
dnf install lsof
dnf install podman
```

2. Edit the `/etc/sysctl.conf` to avoid common errors (ie, `Pod errors due to “too many open files"`, `vm.max_map_count`, etc.) by adding the following lines:
```
fs.inotify.max_user_watches = 524288
fs.inotify.max_user_instances = 512
vm.max_map_count = 262144
```

3. Run the following command to apply the changes made in the previous step:
```shell
sudo sysctl -p
```

4. If the cluster will be used to run Chaos Mesh faults, edit the `/etc/modules-load.d/ebtables.conf` file by adding the following lines:
```
ebtable_broute
ebtable_nat
```

5. Run the following command to apply the changes made in the previous step. **This only has to be done if the machine has not been rebooted as the changes will be applied automatically the next time it boots**:
```bash
sudo modprobe ebtable_broute
sudo modprobe ebtable_nat
```

## Set Up

### Podman

1.  Initialize a Podman machine. Using the following command to generate a machine called `podman-machine-default`.
```shell
podman machine init
```

2. Set the machine's resources.
```shell
podman machine set --cpus 8 -m 16384
```

3. Set the machine to root user
```shell
podman machine set --rootful
```

>[!IMPORTANT]
>Root access is needed because generate IPs for port 80 (used for external access via the Kubernetes Gateway). These ports are protected and without the sufficient priveleges, the tunnel will fail to provision the addresses.

4. Start the Machine
```shell
podman machine start
```

## Cluster Management

Each cluster's kubeconfig is written to the `kubeconfigs` directory (ie, `clusters/minikube/kubeconfigs/minikube-environment`) instead of `~/.kube/config`. The create commands print the `export KUBECONFIG=...` line to run so that kubectl and the `itbench` CLI use the cluster:

```shell
export KUBECONFIG=<path printed by the create command>
kubectl cluster-info
```

### Resource Check

Before creating a cluster, you can compare the machine's CPUs and memory with the cluster's requirements. This needs the ITBench CLI, so run it from the root of the repository after `mise run install:dependencies`. A shortfall is reported as a warning only, and the create commands do not run the check:

```shell
uv run itbench check resources localhost
uv run itbench check resources localhost --only environment
uv run itbench check resources localhost --only orchestrator
```

### Orchestrator Cluster

#### Creation

1. Run the following command from the `clusters/minikube` directory to create a Minikube cluster:
```shell
mise run create:cluster:orchestrator
```

2. Open a new terminal window and run the following command to start the Minikube tunnel
```shell
mise run open:cluster:environment:tunnel
```

#### Deletion

1. In the terminal window running the Minikube tunnel, press `Ctrl` and `C` keys on your keyboard.

2. Run the following command to destroy a Minikube cluster
```shell
mise run destroy:cluster:orchestrator
```

### Environment Cluster

#### Creation

1. Run the following command from the `clusters/minikube` directory to create a Minikube cluster:
```shell
mise run create:cluster:environment
```

The cluster has 3 nodes: the control plane and 2 workers. The task also runs `itbench configure environment` against it, which taints the sandbox worker nodes and needs at least 2 workers. It runs the ITBench CLI from the root of the repository with the `uv` that mise installs, so `mise run install:dependencies` is not needed first. The first run builds the CLI's environment in the repository root.

2. Open a new terminal window and run the following command to start the Minikube tunnel
```shell
mise run open:cluster:environment:tunnel
```

#### Deletion

1. In the terminal window running the Minikube tunnel, press `Ctrl` and `C` keys on your keyboard.

2. Run the following command to destroy a Minikube cluster
```shell
mise run destroy:cluster:environment
```

## Testing

The Minikube integration tests are shell scripts in [`tests/integration`](./tests/integration). Each script passes or fails on its own, and the task fails if any of them fail. They need the following:

- A running cluster, with `KUBECONFIG` exported.
- Minikube tunnel running in another terminal (`load-balancers.sh`).

Run them from the `clusters/minikube` directory with:

```shell
mise run test:integration
```

## Troubleshooting

This section will mainly highlight key issues that one may encounter when running Minikube. Minikube already has an [FAQ](https://minikube.sigs.k8s.io/docs/handbook/troubleshooting/) which contains many more cases.

### RHEL

#### "CrashLoopBackOff" in Chaos-Controller Manager Pods

**Problem:**  The `chaos-controller-manager` pods may enter a `CrashLoopBackOff` state due to the error:
```
"too many files open"
```

**Solution:** Please ensure that you have following the instructions during the RHEL set up highlighted [here](#installation).
