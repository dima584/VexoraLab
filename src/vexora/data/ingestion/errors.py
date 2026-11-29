"""Typed exceptions for the Binance USD-M ingestion pipeline.

Phase 1.0 — Task 1.5: Binance USD-M Historical Data Ingestion.
"""

from __future__ import annotations


class IngestionError(Exception):
    """Base exception for all ingestion pipeline errors."""


class BinanceClientError(IngestionError):
    """Raised when the Binance REST client fails (network, HTTP, parse)."""


class BinanceRateLimitError(BinanceClientError):
    """Raised when Binance returns HTTP 429 (rate limit exceeded)."""


class BinanceIPBanError(BinanceClientError):
    """Raised when Binance returns HTTP 418 (IP ban)."""


class BinanceSymbolError(BinanceClientError):
    """Raised when the requested symbol is not tradable on USD-M Futures."""


class BinanceIntervalError(BinanceClientError):
    """Raised when the requested interval is not supported."""


class IngestionValidationError(IngestionError):
    """Raised when fetched candles fail integrity validation."""


class IngestionGapError(IngestionError):
    """Raised when a gap is detected in the fetched candle series."""


__all__: list[str] = [
    "IngestionError",
    "BinanceClientError",
    "BinanceRateLimitError",
    "BinanceIPBanError",
    "BinanceSymbolError",
    "BinanceIntervalError",
    "IngestionValidationError",
    "IngestionGapError",
]
