"""Shared fixtures for unit tests."""

import io

from pathlib import Path

import pytest

SOURCE_CHECKOUT = Path(__file__).resolve().parents[2]


class _TerminalInput(io.BytesIO):
    """An empty input stream that reports itself as an interactive terminal."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def library_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary repository whose fault, application and targets libraries are those of the source checkout.

    ``ITBENCH_REPOSITORY_PATH`` points at it, so a test can write its own scenarios into
    ``<root>/library/scenarios`` and they still validate against real fault and application ids.
    """
    root = tmp_path / "repository"
    (root / "library").mkdir(parents=True)
    for name in ("faults", "applications", "targets"):
        (root / "library" / name).symlink_to(SOURCE_CHECKOUT / "library" / name, target_is_directory=True)
    monkeypatch.setenv("ITBENCH_REPOSITORY_PATH", str(root))
    return root


@pytest.fixture(autouse=True)
def _isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep ``~/.itbench`` and the trial selection of the environment out of every test.

    The workspace lives under ``$HOME``, so commands that write to it would otherwise write to the real home directory.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("ITBENCH_RUN_ID", "ITBENCH_SCENARIO", "ITBENCH_TRIAL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def terminal_input() -> io.BytesIO:
    """Pass as ``CliRunner.invoke(..., input=terminal_input)`` to make ``sys.stdin.isatty()`` true.

    ``CliRunner`` replaces ``sys.stdin`` while a command runs, so patching ``sys.stdin`` beforehand has no effect.
    Its replacement delegates ``isatty()`` to the input stream, which is what this fixture overrides.
    """
    return _TerminalInput()
