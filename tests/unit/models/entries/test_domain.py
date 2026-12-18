"""Tests for ITBenchDomain enum."""

import pytest

from itbench.models.entries.domain import ITBenchDomain


def test_domain_values() -> None:
    assert ITBenchDomain.ComplianceSecurityOperations == "ciso"
    assert ITBenchDomain.FinancialOperations == "finops"
    assert ITBenchDomain.SiteReliabilityEngineering == "sre"


def test_domain_invalid_value() -> None:
    with pytest.raises(ValueError):
        ITBenchDomain("invalid_domain")
