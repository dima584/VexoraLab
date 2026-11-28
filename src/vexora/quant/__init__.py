"""Vexora quant engine — pure Python 3.12, zero I/O, zero network, zero DB.

This sub-package contains all deterministic quantitative logic:

- Signal computation
- Position sizing
- Risk metrics
- Statistical validation
- Backtesting kernel (future)
- Replay engine (future)

Isolation contract
------------------
Nothing in vexora.quant may import any of the following:
    telegram, executor, sqlite3, config (legacy),
    aiohttp, ccxt, requests, yfinance,
    fastapi, sqlalchemy, alembic, psycopg,
    redis, arq, pickle (stdlib core usage),
    pandas (core — only via approved legacy-import extra).

This package is safe to import in sandboxed, offline and restricted contexts.
Violations are detected by AST analysis in tests/unit/data/test_import_isolation.py.

Phase 1.0 status
----------------
Package skeleton created. Modules will be added in subsequent tasks.
"""
