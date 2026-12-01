"""Main CLI entrypoint for itbench-kops."""

import click

from itbench_kops.cli.commands.create import create_group
from itbench_kops.cli.commands.delete import delete_group
from itbench_kops.cli.commands.export import export_group

EPILOG = """\b
Settings are environment variables, which mise sets in clusters/kops/mise.toml:
  ITBENCH_CLUSTER_BUCKET               name of the S3 bucket that holds the kOps state, not a URL (required)
  ITBENCH_CLUSTER_NAME_PREFIX          prefix of every cluster name (default: itbench-dev)
  ITBENCH_CLUSTER_ENVIRONMENTS         environments in a stack (default: 4)
  ITBENCH_CLUSTER_PARALLELISM          clusters handled at the same time (default: 5)
  AWS_REGION                           AWS region (default: the region `aws configure` is set to)
  ITBENCH_CLUSTER_ZONE                 availability zone (default: first available zone of the region)
  ITBENCH_CLUSTER_KUBERNETES_VERSION   Kubernetes version (default: the kOps stable channel's)
"""


@click.group(
    name="itbench-kops",
    help="itbench-kops - Create, delete and export ITBench kOps clusters on AWS.",
    epilog=EPILOG,
)
@click.version_option(package_name="itbench-kops")
def cli() -> None: ...


cli.add_command(create_group)
cli.add_command(delete_group)
cli.add_command(export_group)


if __name__ == "__main__":
    cli()
