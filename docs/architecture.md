# Vexora Lab — Architecture

**Phase 1.0 | Task 1.0.1 — Project Skeleton**

---

## 1. Phase 0 Audit Summary

The original trading bot (audited from `Vexora_Audit_Source`) was a monolithic
Python application with the following characteristics:

### Reusable without changes
- None. The monolith's tight coupling prevents direct reuse.

### Reusable after refactoring
- Historical OHLCV data (pkl caches): migrable via a restricted import adapter.
- Statistical signal logic: extractable once decoupled from Binance API calls.
- Funding rate data: migrable alongside OHLCV if provenance is preserved.

### Requires replacement
- Data ingestion: tightly coupled to live Binance API; replaced by a
  versioned, offline-first Parquet storage layer.
- Configuration: monolithic `config.py` replaced by explicit environment
  contracts per package boundary.
- Database: SQLite usage replaced by PostgreSQL (Phase 2+) and DuckDB for
  analytical queries.
- Backtesting: event-loop backtester replaced by a deterministic replay engine
  with clean separation from data fetching.
- Logging: Telegram-coupled logging replaced by structured logging to stdout.

### Missing from audit source
- Dedicated data contract layer (Pydantic models).
- Immutable versioned dataset storage.
- Content-addressed dataset manifests.
- Financial Decimal precision for exchange constraints.
- Proper instrument identity (1000PEPE vs PEPE distinction).
- Test coverage for quantitative logic.

### Cannot determine from audit source
- Production database schema (PostgreSQL, excluded from snapshot).
- Research result models (excluded from snapshot).
- Full ML pipeline (partially present, some models excluded).

---

## 2. Target Architecture Overview

```
VexoraLab/
├── src/vexora/
│   ├── quant/          ← Pure deterministic quantitative engine (this phase: skeleton)
│   ├── data/           ← Market data contracts + Parquet storage (this phase: skeleton)
│   ├── web/            ← FastAPI web application (Phase 2+)
│   └── db/             ← SQLAlchemy / PostgreSQL (Phase 2+)
├── tests/
│   └── unit/data/      ← Offline unit tests, no network, no installed packages needed
├── docs/
└── pyproject.toml
```

The fundamental architectural principle is **separation of concerns**:

| Layer         | Technology          | Allowed dependencies          |
|---------------|---------------------|-------------------------------|
| `quant`       | Python 3.12 stdlib  | polars, pyarrow, pydantic     |
| `data`        | Parquet + DuckDB    | polars, pyarrow, duckdb, pydantic |
| `web`         | FastAPI (Phase 2+)  | all                           |
| `db`          | SQLAlchemy (Phase 2+) | all                         |

---

## 3. Module Responsibilities

### `vexora.quant`
Pure Python quantitative engine. Stateless, deterministic, offline-testable.
No I/O of any kind. Safe to import in sandboxed and restricted contexts.

Planned modules (future tasks):
- `vexora.quant.signals` — indicator and signal computation
- `vexora.quant.sizing` — position sizing models
- `vexora.quant.risk` — drawdown, volatility, risk-adjusted metrics
- `vexora.quant.stats` — statistical validation (walk-forward, permutation tests)
- `vexora.quant.replay` — deterministic event replay kernel

### `vexora.data`
Market data contracts, immutable Parquet storage, analytical query layer.

Planned modules (future tasks):
- `vexora.data.contracts` — OHLCV and FundingRate Pydantic models (Task 1.0.2)
- `vexora.data.exchange_info` — instrument specification and exchange metadata (Task 1.0.3)
- `vexora.data.storage` — immutable versioned Parquet writer (Task 1.0.4)
- `vexora.data.duckdb` — DuckDB analytical query layer (Task 1.0.5)
- `vexora.data.manifest` — dataset manifests and content addressing (Task 1.0.6)
- `vexora.data.legacy` — restricted pkl import adapter (Task 1.0.7)

---

## 4. Contract Unit Semantics

### BTC/USDT:USDT (Binance USD-M Perpetual)

| Field                      | Value              | Notes                            |
|----------------------------|--------------------|----------------------------------|
| `exchange_base_unit`       | `"BTC"`            | The asset as traded on Binance   |
| `underlying_token`         | `"BTC"`            | Same as base unit                |
| `underlying_token_multiplier` | `1`             | No scaling                       |
| `contract_size`            | `Decimal("1")`     | 1 BTC per contract               |
| `tick_size`                | `Decimal("0.10")`  | Minimum price increment          |
| `step_size`                | `Decimal("0.001")` | Minimum quantity increment       |

### 1000PEPE/USDT:USDT (Binance USD-M Perpetual)

| Field                      | Value                   | Notes                                  |
|----------------------------|-------------------------|----------------------------------------|
| `exchange_base_unit`       | `"1000PEPE"`            | Binance-quoted base asset              |
| `underlying_token`         | `"PEPE"`                | Actual ERC-20 token                    |
| `underlying_token_multiplier` | `1000`               | 1 exchange unit = 1000 PEPE tokens     |
| `contract_size`            | `Decimal("1")`          | 1 contract unit                        |
| `tick_size`                | `Decimal("0.0000010")`  | Minimum price increment                |
| `step_size`                | `Decimal("100")`        | Minimum quantity in 1000PEPE units     |

> [!IMPORTANT]
> Prices and volumes for 1000PEPE are stored **UNSCALED** — exactly as returned
> by the exchange. The `underlying_token_multiplier` is metadata only.
> Never automatically scale prices or volumes by this multiplier.
> Never silently map `1000PEPE/USDT:USDT` to `PEPEUSDT` Spot or any alias.

---

## 5. Financial Precision

> [!CAUTION]
> Never use binary `float` or `float64` for exchange lot or tick validation.
> Binary floating-point cannot represent many decimal fractions exactly,
> leading to silent comparison errors (e.g., `0.1 + 0.2 ≠ 0.3` in float).

All exchange constraint fields use `decimal.Decimal`:
- `tick_size`, `step_size`
- `min_qty`, `max_qty`
- `min_notional`
- `contract_size`

### Arrow / Parquet representation

| Python type      | Arrow type            | Parquet physical type |
|------------------|-----------------------|-----------------------|
| `decimal.Decimal`| `decimal128(38, 18)`  | `FIXED_LEN_BYTE_ARRAY` |
| `datetime` (UTC) | `timestamp[us, UTC]`  | `INT64`               |
| `str`            | `large_utf8`          | `BYTE_ARRAY`          |
| `int`            | `int64`               | `INT64`               |

---

## 6. Immutable Partition Versioning

### Motivation
Mutable datasets create silent look-ahead bias risk: if a backtest loads data
from a path that gets overwritten, results become non-reproducible.

### Design

Each dataset version occupies an immutable partition identified by:
```
data/parquet/{symbol}/{tf}/v={content_sha256[:16]}/data.parquet
```

#### Three separate identifiers

| Identifier       | Definition                                              |
|------------------|---------------------------------------------------------|
| `file_sha256`    | SHA-256 of the physical Parquet file bytes              |
| `content_sha256` | SHA-256 of the canonical logical data serialization     |
| `dataset_id`     | Derived from: symbol + timeframe + date range + content_sha256 |

The `dataset_id` is **independent of**:
- Physical Parquet encoding
- Filesystem path
- Compression codec
- Row group size

This ensures two files with identical logical data but different physical
encodings share the same `dataset_id`.

#### Canonical serialization for `content_sha256`
1. Sort rows by `open_utc` ascending.
2. For each row, serialize to canonical bytes:
   `symbol|open_utc_iso|open|high|low|close|volume|quote_volume|trade_count`
   using `Decimal` string representation (no trailing zeros stripped).
3. Hash the concatenated byte sequence with SHA-256.

#### Manifest-last commit semantics
1. Write Parquet to a `.staging/` temporary file.
2. Verify: re-read and compare `file_sha256`.
3. Atomic rename to final partition path (`v={content_sha256[:16]}/data.parquet`).
4. Write manifest JSON to a `.staging/` temporary file.
5. Atomic rename to final manifest path.

The manifest is always written **last**. A partition without a manifest is
treated as incomplete and excluded from queries.

#### No-clobber publication
If the target partition path already exists, the write is skipped (idempotent).
An existing committed manifest must **never** be overwritten.
Concurrent writers use platform-appropriate locking:
- Windows: `msvcrt.locking`
- POSIX: `fcntl.flock`

#### Ingestion receipts
When the same logical data is imported from a different provenance source
(e.g., re-importing from a pkl file vs. from a Binance download), a separate
ingestion receipt is created:
```
data/receipts/{dataset_id}/{receipt_id}.json
```
The receipt records the source provenance without modifying the manifest.

---

## 7. Dataset Manifests

Each committed dataset version has a JSON manifest:
```
data/manifests/{symbol}/{tf}/v={content_sha256[:16]}/manifest.json
```

Manifest fields:
```json
{
  "schema_version": "vexora.manifest.v1",
  "dataset_id": "<deterministic id>",
  "symbol": "BTC/USDT:USDT",
  "exchange_base_unit": "BTC",
  "tf_minutes": 60,
  "row_count": 8760,
  "first_open_utc": "2023-01-01T00:00:00+00:00",
  "last_open_utc": "2023-12-31T23:00:00+00:00",
  "file_sha256": "<sha256 of parquet bytes>",
  "content_sha256": "<sha256 of canonical logical data>",
  "created_utc": "2024-01-15T00:00:00+00:00",
  "provenance": {
    "source": "binance_usdm_rest",
    "retrieved_utc": "2024-01-15T00:00:00+00:00"
  }
}
```

---

## 8. Exchange Info Schema

Exchange info records are versioned independently of OHLCV data.

Schema: `vexora.exchange_info.v1`

Fields:
- `symbol` (str)
- `exchange_base_unit` (str)
- `underlying_token` (str)
- `underlying_token_multiplier` (int)
- `contract_size` (Decimal)
- `tick_size` (Decimal)
- `step_size` (Decimal)
- `min_qty` (Decimal)
- `max_qty` (Decimal)
- `min_notional` (Decimal)
- `contract_type` (str: "PERPETUAL" | "DELIVERY" | …)
- `market_status` (str: "TRADING" | "BREAK" | "PRE_DELIVERING" | …)
- `retrieval_utc` (datetime, UTC)

> [!NOTE]
> Historical availability must not be assumed. Exchange info records a
> point-in-time snapshot of the exchange's metadata. For backtesting,
> the appropriate exchange info version must be explicitly selected.

### Funding rate constraints
- Do not apply a universal hard failure at 5% funding rate.
- Use configurable warnings per contract.
- Never silently discard extreme funding observations — log them explicitly.
- Contract-specific constraints may be defined when independently verified.

---

## 9. Symbol Resolution Rules

1. All symbol lookups are **exact string matches** on the canonical Vexora form.
2. Never silently resolve an ambiguous symbol (e.g., `PEPE` → `1000PEPE/USDT:USDT`).
3. Legacy aliases from the original trading bot must carry explicit source provenance.
4. Spot symbols (`BTCUSDT`) must never be silently mapped to Futures (`BTC/USDT:USDT`).
5. The `1000PEPE/USDT:USDT` identity is preserved exactly — never normalized to `PEPEUSDT`.

---

## 10. Multi-Timeframe AsOf Joins

When joining data from different timeframes (e.g., using 1h signals in a 1m
backtest), strict `asof` semantics apply:

- The join key is `open_utc`.
- Only data with `open_utc <= current_bar.open_utc` is eligible (no look-ahead).
- The 1h candle's data is available only after its `close_utc` has passed.
- Closed-candle boundary: a candle is considered "closed" and available for
  signals at `open_utc + tf_minutes` (exclusive upper bound).

---

## 11. Look-Ahead Bias Prevention

The following invariants are enforced at the architecture level:

1. **Immutable partitions**: datasets cannot be silently updated after creation.
2. **Closed-candle boundary**: signals are computed only on completed candles.
3. **AsOf join semantics**: no future data leaks into joins.
4. **Deterministic replay**: the replay engine processes events in strict
   chronological order with no lookahead buffer.
5. **Split-adjusted prices**: if price adjustments are applied, they are
   applied consistently using only information available at that point in time.

---

## 12. Lock File Status

| Tool       | Status                                        |
|------------|-----------------------------------------------|
| `uv`       | **NOT installed** — lock file not generated   |
| `uv.lock`  | Cannot be generated; do not fabricate         |

To generate once `uv` is installed:
```powershell
uv lock --python 3.12
```

Alternative (requires network, pip-tools):
```powershell
pip install pip-tools
pip-compile --generate-hashes pyproject.toml -o requirements.lock
```

The `uv.lock` file, once generated, **should be committed** to version control
to ensure reproducible builds across environments.

---

## 13. Phase Roadmap

| Phase | Task    | Description                                   | Status     |
|-------|---------|-----------------------------------------------|------------|
| 1.0   | 1.0.1   | Project skeleton + import isolation tests     | ✅ Complete |
| 1.0   | 1.0.2   | OHLCV and FundingRate Pydantic contracts      | Pending    |
| 1.0   | 1.0.3   | ExchangeInfo and instrument specification     | Pending    |
| 1.0   | 1.0.4   | Parquet storage layer (immutable versioning)  | Pending    |
| 1.0   | 1.0.5   | DuckDB analytical query layer                 | Pending    |
| 1.0   | 1.0.6   | Dataset manifests and content addressing      | Pending    |
| 1.0   | 1.0.7   | Legacy PKL import adapter                     | Pending    |
| 2.0   | —       | FastAPI web application + PostgreSQL          | Future     |
| 3.0   | —       | React / TypeScript frontend                   | Future     |
