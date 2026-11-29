"""Typed exceptions for the funding rate data pipeline.

Phase 1.0 — Task 1.8: Funding Rate Data & Backtest Accounting.
"""

from __future__ import annotations


class FundingRateError(Exception):
    """Base exception for all funding rate pipeline errors."""


class FundingClientError(FundingRateError):
    """Raised when the funding rate REST client fails (network, HTTP, parse)."""


class FundingRateLimitError(FundingClientError):
    """Raised when Binance returns HTTP 429 (rate limit exceeded)."""


class FundingIPBanError(FundingClientError):
    """Raised when Binance returns HTTP 418 (IP ban)."""


class FundingSymbolError(FundingClientError):
    """Raised when the requested symbol is not valid for funding rates."""


class FundingValidationError(FundingRateError):
    """Raised when fetched funding events fail integrity validation."""


class FundingStorageError(FundingRateError):
    """Raised when funding Parquet storage operations fail."""


class FundingManifestError(FundingRateError):
    """Raised when funding manifest operations fail."""


class FundingCatalogError(FundingRateError):
    """Raised when funding DuckDB catalog operations fail."""


__all__: list[str] = [
    "FundingRateError",
    "FundingClientError",
    "FundingRateLimitError",
    "FundingIPBanError",
    "FundingSymbolError",
    "FundingValidationError",
    "FundingStorageError",
    "FundingManifestError",
    "FundingCatalogError",
]
