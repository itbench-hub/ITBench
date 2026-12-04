## Developing for ITBench

This document will detail how to set up a developer environment for contributing to ITBench.

>[!IMPORTANT]
>**When creating a pull requests, please ensure that all the commits are signed. The request will not be reviewed or accepted otherwise.**

## Required Software

Please follow the requirements listed [here](../getting-started/scenarios.md#required-software).

>[!TIP]
>See [here](./software.md) for a comprehensive list of the ITBench software stack.

## Installation

Please follow the instructions listed [here](../getting-started/scenarios.md#installation).

## Set Up

1. From the root directory of this repository, run the following command:
```shell
mise install
mise run install:dependencies:dev
```

2. From the root directory of this repository, run the following command:
```shell
mise run install:lefthook
```

## Next Steps

Check out this directory for guides on how to further contribute to ITBench. Please see the documentation [here](../library/) for more information about the various faults and scenarios offered by the project, along with other supported softwares.
