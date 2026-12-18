"""Domain definitions for ITBench."""

from enum import StrEnum


class ITBenchDomain(StrEnum):
    """Supported domains for scenario configurations."""

    ComplianceSecurityOperations = "ciso"
    FinancialOperations = "finops"
    SiteReliabilityEngineering = "sre"
