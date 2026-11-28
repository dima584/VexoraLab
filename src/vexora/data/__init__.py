"""Vexora data infrastructure — market data contracts, storage, validation.

This sub-package provides:

- Canonical OHLCV and funding-rate data contracts (Pydantic v2 models)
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
- Windows-compatible file locking (msvcrt on Windows, fcntl on POSIX)
- Legacy PKL import adapter (requires [legacy-import] extra)

Isolation contract
------------------
Nothing in vexora.data may import any of the following:
    telegram, executor, sqlite3, config (legacy),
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

Phase 1.0 status
----------------
Package skeleton created. Modules will be added in subsequent tasks:
    1.0.2 — OHLCV and FundingRate data contracts
    1.0.3 — ExchangeInfo and instrument specification
    1.0.4 — Parquet storage layer
    1.0.5 — DuckDB analytical layer
    1.0.6 — Dataset manifests and content addressing
    1.0.7 — Legacy PKL import adapter
"""
