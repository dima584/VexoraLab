"""Binance USD-M historical data ingestion pipeline.

Phase 1.0 — Task 1.5: Binance USD-M Historical Data Ingestion.

Public API
----------
Client: BinanceRestClient, interval_to_minutes, minutes_to_interval
Pipeline: IngestionPipeline, IngestionResult
Symbol mapping: _vexora_to_binance_symbol, _binance_to_vexora_symbol
Errors: IngestionError, BinanceClientError, BinanceRateLimitError,
        BinanceIPBanError, BinanceSymbolError, BinanceIntervalError,
        IngestionValidationError, IngestionGapError
"""

from __future__ import annotations

from .client import (
    BinanceRestClient,
    interval_to_minutes,
    minutes_to_interval,
)
from .errors import (
    BinanceClientError,
    BinanceIPBanError,
    BinanceIntervalError,
    BinanceRateLimitError,
    BinanceSymbolError,
    IngestionError,
    IngestionGapError,
    IngestionValidationError,
)
from .pipeline import (
    IngestionPipeline,
    IngestionResult,
    _binance_to_vexora_symbol,
    _vexora_to_binance_symbol,
)

__all__: list[str] = [
    "BinanceRestClient",
    "interval_to_minutes",
    "minutes_to_interval",
    "IngestionPipeline",
    "IngestionResult",
    "_vexora_to_binance_symbol",
    "_binance_to_vexora_symbol",
    "IngestionError",
    "BinanceClientError",
    "BinanceRateLimitError",
    "BinanceIPBanError",
    "BinanceSymbolError",
    "BinanceIntervalError",
    "IngestionValidationError",
    "IngestionGapError",
]
