# VEXORA LAB — AGENTS.md

This file documents workspace conventions for AI coding agents (Antigravity,
Codex, Claude Code, Cursor, etc.) working on the Vexora Lab project.

---

## Project root

The **only writable project root** is this directory:

```
VexoraLab/
```

---

## Read-only audit source

The original trading bot snapshot lives at:

```
C:\Users\nezol\Desktop\LLM\Vexora_Audit_Source\
```

or as the uploaded ZIP:

```
C:\Users\nezol\.gemini\antigravity\brain\2aff9e91-c582-4d48-a52b-edd363b44bf4\.user_uploaded\media_1795813232904_e73fda5f.zip
```

**NEVER modify or delete anything inside `Vexora_Audit_Source` or the ZIP.**
It is a sanitized snapshot used for reference only.
Some databases, models, and configurations were intentionally excluded.
Do not assume excluded components do not exist.

---

## Absolutely forbidden operations

Regardless of which task you are working on, **never**:

1. Connect to Binance or any external API without explicit user authorization.
2. Import `telegram`, `ccxt`, `aiohttp`, `requests`, or `yfinance` inside
   `vexora.quant` or `vexora.data`.
3. Import `sqlite3` (stdlib), `sqlalchemy`, `alembic`, or `psycopg` inside
   `vexora.quant` or `vexora.data`.
4. Import `fastapi`, `redis`, or `arq` inside `vexora.quant` or `vexora.data`.
5. Use `pickle` outside the approved `_RestrictedLegacyUnpickler` adapter
   in the `[legacy-import]` optional extra.
   **Pickle is NOT a complete security boundary** — only use it with
   internally-generated pkl files from the original trading bot.
6. Run database migrations without explicit authorization.
7. Execute live trading scripts.
8. Install packages without explicit authorization.
9. Fabricate `uv.lock` or any lock file.
10. Create files outside `VexoraLab/`.

---

## Module isolation rules

| Module          | May import                          | Must NOT import                                   |
|-----------------|-------------------------------------|---------------------------------------------------|
| `vexora.quant`  | stdlib, `decimal`, `datetime`       | telegram, ccxt, requests, aiohttp, sqlite3,       |
|                 | `polars`, `pyarrow`, `duckdb`,      | config (legacy), fastapi, sqlalchemy, alembic,    |
|                 | `pydantic`                          | psycopg, redis, arq, yfinance, pandas (core)      |
| `vexora.data`   | same as `vexora.quant`              | same as `vexora.quant` + pickle outside adapter   |
| `vexora.web`    | anything (future phase)             | —                                                 |
| `vexora.db`     | anything (future phase)             | —                                                 |

Isolation is verified by `tests/unit/data/test_import_isolation.py` using
AST analysis — no packages need to be installed to run this test.

---

## Instrument identity and contract unit semantics

### BTC/USDT:USDT
- `exchange_base_unit = "BTC"`
- `underlying_token = "BTC"`
- `underlying_token_multiplier = 1`
- `contract_size = Decimal("1")`

### 1000PEPE/USDT:USDT
- `exchange_base_unit = "1000PEPE"` ← the Binance-quoted base asset
- `underlying_token = "PEPE"` ← the actual ERC-20 token
- `underlying_token_multiplier = 1000`
- Prices and volumes are stored **UNSCALED** (as quoted by the exchange).
- **Never** silently map `1000PEPE/USDT:USDT` to `PEPEUSDT` Spot or any alias.
- Always require explicit source provenance for legacy symbol aliases.

### Financial precision
- All tick sizes, step sizes, quantity bounds, and notional minimums use
  `decimal.Decimal` — never `float`.
- Parquet/Arrow representation: `decimal128(38, 18)`.
- Never use binary `float64` for exchange lot or tick validation.

---

## Storage and manifest conventions

- Partitions use an **immutable versioning** scheme:
  `v={logical_content_sha256[:16]}`
- Datasets are identified by `dataset_id` derived from logical content,
  **not** from the physical Parquet encoding or filesystem path.
- Three separate identifiers are maintained:
  - `file_sha256` — hash of the physical Parquet file bytes
  - `content_sha256` — hash of the canonical logical data representation
  - `dataset_id` — stable identifier derived from symbol, timeframe, range, and content
- Manifests are written **last** (manifest-last commit semantics).
- An existing committed manifest must **never** be overwritten.
- Concurrent publication uses no-clobber file operations and platform-appropriate
  file locking (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX).

---

## Phase tagging convention

All implementation tasks are tagged as `Phase X.Y — Task X.Y.Z`.

Do not start a new task without explicit user authorization.
Always stop at the approved task boundary and report results.

Current status: **Phase 1.0 — Task 1.0.2 (Data Layer MVP) — COMPLETE**

---

## Python and tooling

- **Python**: `>=3.12,<3.13` (Python 3.12.10 available locally)
- **Package manager**: `uv` (NOT currently installed — do not install without approval)
- **Layout**: `src/` layout — `src/vexora/`
- **Build backend**: `hatchling`
- **Windows compatibility**: required throughout
- **Lock file**: `uv.lock` — cannot be generated until `uv` is installed;
  do not fabricate it

---

## Workspace layout

```
VexoraLab/
├── src/
│   └── vexora/
│       ├── __init__.py        # Package root, __version__
│       ├── quant/
│       │   └── __init__.py    # Quant engine skeleton
│       └── data/
│           ├── __init__.py    # Package exports
│           ├── errors.py      # Typed data-layer exceptions
│           ├── symbols.py     # Instrument identity and legacy symbol provenance
│           ├── timestamps.py  # UTC timestamps, half-open intervals, timeframe validation
│           ├── contracts.py   # Pydantic v2 models: OHLCVRow, ExchangeInfo
│           ├── validation.py  # OHLCV validation (chronology, duplicates, gaps, OHLC, volume)
│           ├── storage.py     # Immutable Parquet storage with versioned partitions
│           ├── manifest.py    # Dataset manifests with content_sha256 and dataset_id
│           └── catalog.py     # DuckDB dataset registry and analytical query layer
├── tests/
│   ├── __init__.py
│   └── unit/
│       ├── __init__.py
│       └── data/
│           ├── __init__.py
│           ├── fixtures.py    # Synthetic stdlib-only test fixtures
│           ├── test_import_isolation.py  # AST-based isolation check
│           ├── test_errors.py
│           ├── test_symbols.py
│           ├── test_timestamps.py
│           ├── test_contracts.py
│           ├── test_validation.py
│           ├── test_storage.py
│           ├── test_manifest.py
│           ├── test_catalog.py
│           └── test_integration_pipeline.py
├── docs/
│   └── architecture.md        # Phase 0 audit + Phase 1.0 design decisions
├── pyproject.toml
├── .gitignore
├── AGENTS.md                  # This file
└── README.md
```
