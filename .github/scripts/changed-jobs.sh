#!/usr/bin/env bash
# Print `<job>=true|false` lines (for $GITHUB_OUTPUT) saying whether a pull request changes anything a CI job uses.
#
# Usage: changed-jobs.sh <base-sha> <workflow-file>
#
# <workflow-file> is the calling workflow. Editing it, or this script, runs every job of that workflow.
#
# This is the single place that maps jobs to paths. A job is affected by what its `mise` tasks run, what its
# Dockerfile copies, and what those read in turn, so keep the groups below in line with mise*.toml.
#
# It fails open: when the base commit is missing or cannot be fetched, every job is reported as changed.
set -euo pipefail

base="${1:-}"
workflow="${2:?usage: changed-jobs.sh <base-sha> <workflow-file>}"

run_all=false
if [[ -z "$base" || "$base" =~ ^0+$ ]]; then
  run_all=true
else
  git fetch --no-tags --depth=1 --quiet origin "$base" 2>/dev/null || true
  git cat-file -e "$base^{commit}" 2>/dev/null || run_all=true
fi

if [[ "$run_all" == true ]]; then
  echo "No usable base commit (base='${base}'): running every job." >&2
else
  echo "Changed files since ${base}:" >&2
  git diff --name-only "$base" HEAD >&2 || true
fi

# True when any of the given pathspecs differs between the base commit and HEAD.
changed() {
  [[ "$run_all" == true ]] && return 0
  # `git diff --quiet` exits 1 on a difference and >1 on an error; treat both as changed.
  ! git diff --quiet "$base" HEAD -- "$@"
}

# emit <job> <pathspec>...
emit() {
  local job=$1
  shift
  if changed "$@" "$workflow" .github/scripts/changed-jobs.sh; then
    echo "${job}=true"
    echo "  ${job}: run" >&2
  else
    echo "${job}=false"
    echo "  ${job}: skip" >&2
  fi
}

# `mise` reads the config in the directory it runs from and every one above it, so a job that works in clusters/<name>
# or components also reads the root config. Each clusters/<name> directory is already watched as a whole, so only the
# root and components configs are listed here.
mise_base=(mise.toml mise.lock)
mise_components=(components/mise.toml components/mise.lock)

# What `mise run install:dependencies:dev` installs: `uv sync` (pyproject.toml, uv.lock) and the Ansible collections.
python_dependencies=(pyproject.toml uv.lock requirements.yaml)

# Files shared by every pytest run under tests/integration.
integration_conftest=(tests/integration/__init__.py tests/integration/conftest.py)

# Everything `itbench deploy environment` runs. Molecule scenarios have their own jobs.
ansible_environment=(
  project/manage_environment.yaml
  project/roles/agents
  project/roles/applications
  project/roles/cluster
  project/roles/recorders
  project/roles/tools
  ':(exclude)project/roles/*/molecule/*'
  inventory
  ansible.cfg
)

# Each scenario's create.yml and destroy.yml import the `cluster` and `tools` roles, molecule.yml passes
# --inventory=<repo>/inventory, and `install:dependencies:dev` runs `itbench generate passwords ansible-vault` (src).
molecule_environment=(
  src
  project/roles/cluster
  project/roles/tools
  inventory
  ansible.cfg
  clusters/kind
  "${python_dependencies[@]}"
  "${mise_base[@]}"
)

# The image workflows also depend on the reusable build workflows.
image_workflows=(.github/workflows/_build-image.yaml .github/workflows/_build-component-images.yaml)

# run-unit-tests.yaml
emit unit-cli src tests library project/roles/applications/files/kustomize/bank_of_anthos/build_base.py \
  "${python_dependencies[@]}" "${mise_base[@]}"
emit unit-kops-cli clusters/kops "${mise_base[@]}"

# run-functional-tests.yaml
# Runs the CLI and the real playbooks, so it watches the waiter playbook and role as well as the code and the library.
emit functional-cli src tests/functional library project/execute_waiter.yaml project/roles/waiters \
  ':(exclude)project/roles/*/molecule/*' inventory ansible.cfg requirements.yaml \
  "${python_dependencies[@]}" "${mise_base[@]}"

# run-integration-tests.yaml
emit integration-clickhouse-recorder components/recorders/clickhouse "${mise_base[@]}" "${mise_components[@]}"
emit integration-prometheus-recorder components/recorders/prometheus "${mise_base[@]}" "${mise_components[@]}"
emit integration-topology-writer components/telemetry/topology "${mise_base[@]}" "${mise_components[@]}"
emit integration-cli src tests/integration/cli "${integration_conftest[@]}" \
  clusters/kind "${ansible_environment[@]}" "${python_dependencies[@]}" \
  "${mise_base[@]}"
# Renders the overlays against the pinned upstream commits; needs no cluster.
emit integration-kustomize src tests/integration/kustomize "${integration_conftest[@]}" \
  project/roles/applications/files/kustomize inventory/group_vars/all/github_tag.yaml \
  "${python_dependencies[@]}" "${mise_base[@]}"
emit integration-kops-cli clusters/kops "${mise_base[@]}"
emit integration-kind clusters/kind src "${python_dependencies[@]}" "${mise_base[@]}"
emit integration-minikube clusters/minikube src "${python_dependencies[@]}" "${mise_base[@]}"

# run-molecule-tests.yaml
emit molecule-agents project/roles/agents "${molecule_environment[@]}"
emit molecule-faults project/roles/faults "${molecule_environment[@]}"
emit molecule-waiters project/roles/waiters "${molecule_environment[@]}"

# run-e2e-tests.yaml
# A full live run: deploy a scenario to a Kind cluster, inject and remove faults, then undeploy. It is a smoke test of
# the whole deployment, so it watches everything a deployment reads. Only molecule scenarios and tests are left out.
emit e2e src library clusters/kind \
  project/manage_environment.yaml project/execute_injection.yaml project/remove_faults.yaml project/execute_waiter.yaml project/roles \
  ':(exclude)project/roles/*/molecule/*' \
  inventory ansible.cfg "${python_dependencies[@]}" "${mise_base[@]}"

# test-component-images.yaml
emit image-clickhouse-recorder components/recorders/clickhouse ':(exclude)*_test.go' "${image_workflows[@]}"
emit image-prometheus-recorder components/recorders/prometheus ':(exclude)*_test.go' "${image_workflows[@]}"
emit image-topology-writer components/telemetry/topology ':(exclude)*_test.go' "${image_workflows[@]}"
emit image-opentelemetry-collector components/opentelemetry/collector "${image_workflows[@]}"
emit image-hello-bench components/faults/common/hello-bench "${image_workflows[@]}"
# bench-runner builds the root Dockerfile, which copies exactly these paths.
emit image-bench-runner Dockerfile .dockerignore mise.minimal.toml mise.minimal.lock pyproject.toml uv.lock requirements.yaml README.md \
  src inventory project scenarios library "${image_workflows[@]}"

# lint.yaml
# ansible-lint scans every YAML file except the paths excluded in .ansible-lint (.github, archive, clusters, library).
emit lint-ansible project inventory components requirements.yaml ansible.cfg .ansible-lint \
  "${python_dependencies[@]}" "${mise_base[@]}"
# `mise run lint:go` (components/mise.toml) vets and format-checks the three Go modules, test files included.
emit lint-go components/recorders/clickhouse components/recorders/prometheus components/telemetry/topology \
  "${mise_base[@]}" "${mise_components[@]}"
# `mise run lint:python` runs `ruff check src tests` with the ruff settings in pyproject.toml.
emit lint-python src tests pyproject.toml uv.lock "${mise_base[@]}"
