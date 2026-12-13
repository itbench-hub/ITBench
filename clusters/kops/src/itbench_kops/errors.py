"""Exceptions shared by the other modules. Nothing here depends on the command line."""


class CLIError(Exception):
    """Base class for every failure the tool expects, so the command line can report it without a traceback."""


class AWSError(CLIError):
    """An AWS call (or a step around it) failed."""


class ConfigError(CLIError):
    """The configuration (environment variables) is invalid."""


class ITBenchError(CLIError):
    """The ITBench CLI of the repository root failed for one cluster."""


class KOpsError(CLIError):
    """A kops invocation (or a step around it) failed for one cluster."""
