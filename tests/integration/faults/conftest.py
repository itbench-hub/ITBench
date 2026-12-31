"""The ``--scenario`` option of the alert integration tests and the scenarios they run."""

import pytest

# The scenarios that have a test. Add one here once its declared alerts are known to fire.
SCENARIOS = (31,)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--scenario",
        action="append",
        type=int,
        default=[],
        dest="scenarios",
        metavar="ID",
        help="Scenario to run the alert test for. May be repeated. Default: every scenario with an alert test.",
    )


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Give ``scenario_id`` the requested scenarios, or all of them when none is requested."""
    if "scenario_id" not in metafunc.fixturenames:
        return
    requested = list(dict.fromkeys(metafunc.config.getoption("scenarios", default=None) or SCENARIOS))
    unknown = sorted(set(requested) - set(SCENARIOS))
    if unknown:
        message = f"No alert test for scenarios {unknown}. Scenarios with one: {list(SCENARIOS)}"
        raise pytest.UsageError(message)
    metafunc.parametrize("scenario_id", requested, ids=[f"scenario-{scenario_id}" for scenario_id in requested])
