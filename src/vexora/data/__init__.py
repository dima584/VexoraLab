"""Vexora data infrastructure — market data contracts, storage, validation.

This sub-package provides:

- Canonical OHLCV data contracts (Pydantic v2 models)
- Binance USD-M Futures market identity and instrument specification
- Explicit UTC timestamp conventions and closed-candle boundary validation
- OHLCV integrity checks (monotonicity, non-negative values, OHLC relationships)
- Duplicate and missing candle detection
- Immutable Parquet storage with versioned partition schemas
  (partition key: v={content_sha256[:16]}, manifest-last commit semantics)
- DuckDB analytical query layer
- Dataset manifests with SHA-256 checksums
  (file_sha256, logical content_sha256, dataset_id separated)
- Deterministic dataset identification independent of physical encoding
- Exchange info records with financial Decimal precision

Modules
-------
errors          Typed data-layer exceptions.
symbols         Instrument identity and legacy symbol provenance.
timestamps      UTC-aware timestamps, half-open candle intervals, timeframe validation.
contracts       Pydantic v2 models: OHLCVRow, ExchangeInfo.
validation      OHLCV validation (chronology, duplicates, gaps, OHLC, volume).
storage         Immutable Parquet storage with versioned partitions.
manifest        Dataset manifests with content_sha256 and dataset_id.
catalog         DuckDB dataset registry and analytical query layer.

Isolation contract
------------------
Nothing in vexora.data may import any of the following:
    telegram, executor, sqlite3 (stdlib), config (legacy),
    aiohttp, ccxt, requests, yfinance,
    fastapi, sqlalchemy, alembic, psycopg,
    redis, arq, pickle (outside the approved _RestrictedLegacyUnpickler adapter).

Violations are detected by AST analysis in tests/unit/data/test_import_isolation.py.

Contract unit semantics
-----------------------
1000PEPE/USDT:USDT (Binance USD-M Futures):
    exchange_base_unit          = "1000PEPE"
    underlying_token            = "PEPE"
    underlying_token_multiplier = 1000
    Prices and volumes stored UNSCALED (as quoted by the exchange).
    No automatic scaling is applied.

BTC/USDT:USDT (Binance USD-M Futures):
    exchange_base_unit          = "BTC"
    underlying_token            = "BTC"
    underlying_token_multiplier = 1
    contract_size               = Decimal("1")  (1 BTC per contract)

Precision policy
----------------
OHLCV market-series prices and volume columns use Float64 (float).
Exchange metadata and exact contract/order constraints (tick size, step size,
min/max quantity, min notional, contract size) use decimal.Decimal.

Phase 1.0 status
----------------
Task 1.0.2 — Data Layer MVP: COMPLETE
Modules: errors, symbols, timestamps, contracts, validation,
         storage, manifest, catalog.
"""

from __future__ import annotations

from .catalog import DatasetCatalog
from .contracts import ExchangeInfo, OHLCVRow, ohlcv_row_from_dict
from .errors import (
    CatalogError,
    ManifestError,
    StorageError,
    SymbolError,
    TimestampError,
    ValidationError,
    VexoraDataError,
)
from .manifest import compute_content_sha256, compute_dataset_id, write_manifest
from .storage import OHLCV_COLUMNS, OHLCV_SCHEMA, compute_file_sha256, read_parquet, store_ohlcv
from .validation import validate_no_future_data, validate_ohlcv_rows
from .symbols import (
    InstrumentIdentity,
    get_instrument,
    is_known_symbol,
    resolve_legacy_alias,
    sanitize_symbol_for_path,
)
from .timestamps import close_time, ensure_utc, is_candle_closed, is_utc_aware, utc_now, validate_timeframe

__all__: list[str] = [
    # errors
    "VexoraDataError",
    "ValidationError",
    "StorageError",
    "ManifestError",
    "CatalogError",
    "SymbolError",
    "TimestampError",
    # symbols
    "InstrumentIdentity",
    "get_instrument",
    "is_known_symbol",
    "resolve_legacy_alias",
    "sanitize_symbol_for_path",
    # timestamps
    "ensure_utc",
    "utc_now",
    "is_utc_aware",
    "close_time",
    "is_candle_closed",
    "validate_timeframe",
    # contracts
    "OHLCVRow",
    "ExchangeInfo",
    "ohlcv_row_from_dict",
    # validation
    "validate_ohlcv_rows",
    "validate_no_future_data",
    # storage
    "OHLCV_SCHEMA",
    "OHLCV_COLUMNS",
    "compute_file_sha256",
    "store_ohlcv",
    "read_parquet",
    # manifest
    "compute_content_sha256",
    "compute_dataset_id",
    "write_manifest",
    # catalog
    "DatasetCatalog",
]
