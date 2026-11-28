"""Vexora Lab — quantitative trading research platform.

Package structure
-----------------
vexora.quant
    Pure Python quantitative engine. Zero I/O, zero network, zero database.
    Safe to import in any context including restricted environments.

vexora.data
    Market data contracts, immutable Parquet storage, DuckDB analytical layer,
    and dataset manifests with SHA-256 content addressing.

vexora.web  (future — Phase 2+)
    FastAPI application layer. NOT present in this phase.

vexora.db   (future — Phase 2+)
    SQLAlchemy / PostgreSQL persistence layer. NOT present in this phase.

Isolation guarantee
-------------------
vexora.quant and vexora.data must NEVER import:
    telegram, executor, sqlite3 (stdlib), config (legacy),
    aiohttp, ccxt, requests, yfinance,
    fastapi, sqlalchemy, alembic, psycopg,
    redis, arq,
    pickle (outside the approved legacy-import adapter).

This invariant is enforced by tests/unit/data/test_import_isolation.py
using AST analysis — no packages need to be installed to verify it.

Financial precision
-------------------
All tick sizes, step sizes, quantity bounds and notional minimums use
decimal.Decimal. Arrow/Parquet representation uses decimal128(38, 18).

Versioning
----------
Follows semantic versioning. The minor version increments with each
completed Phase (1.0, 1.1, …). Breaking changes increment the major version.
"""

__version__: str = "0.1.0"
__all__: list[str] = ["__version__"]
