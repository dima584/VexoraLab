# VexoraLab

**A quantitative research and backtesting platform for systematic trading strategies.**

`WORK IN PROGRESS — ACTIVE DEVELOPMENT`

---

## Overview

VexoraLab is an actively developed research platform designed to organize market data, run systematic trading experiments, evaluate strategy performance, and support quantitative research workflows.

The core problem VexoraLab addresses is the fragmentation between market data management, backtesting execution, and performance analysis. Most trading research environments treat these as separate tools, leading to reproducibility issues, configuration drift, and difficulty comparing experiments systematically.

VexoraLab provides a unified research loop:

```
Market Data → Dataset Catalog → Backtesting Engine → Research Runs →
Performance Metrics → Experiment Comparison → Analytics Dashboard
```

The goal is not merely to run backtests, but to rigorously validate whether a strategy possesses a genuine statistical edge — separating signal from luck through walk-forward validation, out-of-sample testing, and transparent performance reporting.

---

## Current Features

### Implemented

**Data Layer**
- Market data catalog with DuckDB-backed registry
- OHLCV data storage in immutable, versioned Parquet partitions
- Dataset manifests with content-addressed identification (`content_sha256`, `dataset_id`)
- Funding rate data integration with same versioning guarantees
- Multi-asset instrument identity (BTC/USDT, 1000PEPE/USDT, etc.) with explicit contract unit semantics
- Data ingestion pipeline from Binance with validation (chronology, gaps, OHLC relationships, volume)

**Backtesting & Research Engine**
- Deterministic replay engine with event-driven execution simulation
- SMA Crossover strategy (reference implementation)
- Configurable trading costs: taker fees, slippage, leverage, margin utilization limits
- Funding payment accounting with multiple timing policies
- Walk-forward validation with configurable lookback/test/step windows
- Research run registry (DuckDB) storing full experiment metadata and results
- JSON report export with deterministic output (no NaN, stable ordering)

**Analytics & Metrics**
- Capital metrics: net PnL, return %, final equity, max drawdown (absolute & %)
- Risk-adjusted metrics: Sharpe ratio, Sortino ratio, profit factor, expectancy
- Trade-level analytics: win rate, average win/loss, PnL distribution histogram
- Funding reconciliation: trading fees, funding PnL, gross/net PnL breakdown
- Open position reporting with mark-to-market and unrealized PnL

**Experiment Comparison**
- Side-by-side comparison of 2–10 research runs
- Config compatibility assessment: comparable / conditional / not_comparable
- Metric-level comparability classification with reasons
- Configuration difference detection across cost, portfolio, funding, strategy params
- Stable ordering preservation for reproducible comparison tables

**Frontend Dashboard (React + TypeScript + Vite + Tailwind)**
- **Overview**: Key metrics, latest run equity curve, recent runs table
- **Run Detail**: KPI cards, Equity Curve chart, Drawdown chart, Trade Analytics, Trading Costs, PnL Distribution, Closed Trades table, Open Position panel
- **Compare Experiments**: Paginated run discovery with search/filter, multi-select, comparison table with compatibility badges
- **Run Backtest**: Form-driven backtest launch with dataset selection
- **Market Data**: Dataset browser with catalog statistics
- Recharts visualizations with consistent theming and tooltips

---

### In Progress

- Expanded multi-asset historical data coverage (additional symbols, timeframes)
- Unified Signal Research Engine — integrating historical signals and executions
- ML feature and label research workflows
- Advanced walk-forward robustness and regime analysis
- Improved production readiness (authentication, deployment, monitoring)

---

## Technology Stack

| Layer | Technology |
|-------|------------|
| **Backend Language** | Python ≥3.12,<3.13 |
| **API Framework** | FastAPI |
| **Analytical Database** | DuckDB |
| **Data Storage** | Apache Parquet (pyarrow) |
| **Data Processing** | Polars |
| **Validation/Serialization** | Pydantic v2 |
| **Frontend Framework** | React 18 + TypeScript |
| **Build Tool** | Vite |
| **Styling** | Tailwind CSS |
| **Charts** | Recharts |
| **Routing** | React Router v6 |
| **Testing** | pytest (backend), TypeScript strict mode (frontend) |
| **Linting** | Ruff (Python), ESLint/TypeScript (frontend) |
| **Package Manager** | uv (Python), npm (frontend) |

---

## Architecture

### High-Level Data Flow

```mermaid
flowchart LR
    A[Binance API] --> B[Ingestion Pipeline]
    B --> C[Versioned Parquet Storage]
    C --> D[DuckDB Catalog]
    D --> E[Dataset Loader]
    E --> F[Backtesting Engine]
    F --> G[Research Run Registry]
    G --> H[Performance Metrics]
    H --> I[Experiment Comparison]
    I --> J[Analytics Dashboard]
    G --> J
```

### Repository Structure

```
VexoraLab/
├── src/
│   └── vexora/
│       ├── __init__.py
│       ├── api/                    # FastAPI application
│       │   ├── main.py
│       │   ├── deps.py
│       │   ├── schemas.py          # Pydantic request/response models
│       │   ├── comparison.py       # Experiment comparison logic
│       │   └── routes/             # API route modules
│       │       ├── health.py
│       │       ├── overview.py
│       │       ├── datasets.py
│       │       ├── runs.py
│       │       ├── backtest.py
│       │       └── compare.py
│       ├── data/                   # Market data layer
│       │   ├── __init__.py
│       │   ├── contracts.py        # OHLCV, FundingRate, ExchangeInfo models
│       │   ├── validation.py       # Data quality checks
│       │   ├── storage.py          # Immutable Parquet writer
│       │   ├── manifest.py         # Dataset manifests & content addressing
│       │   ├── catalog.py          # DuckDB analytical query layer
│       │   ├── symbols.py          # Instrument identity & legacy aliases
│       │   ├── timestamps.py       # UTC handling, timeframe validation
│       │   ├── errors.py           # Typed exceptions
│       │   ├── ingestion/          # Binance ingestion pipeline
│       │   │   ├── client.py
│       │   │   ├── pipeline.py
│       │   │   └── errors.py
│       │   └── funding/            # Funding rate specific modules
│       │       ├── client.py
│       │       ├── contracts.py
│       │       ├── storage.py
│       │       ├── manifest.py
│       │       └── pipeline.py
│       └── quant/                  # Quantitative engine
│           ├── __init__.py
│           └── backtest/           # Backtesting & research
│               ├── engine.py       # Deterministic replay engine
│               ├── models.py       # Trade, Position, Signal models
│               ├── analytics.py    # Performance metrics
│               ├── costs.py        # Fee/slippage/funding accounting
│               ├── portfolio.py    # Margin & portfolio management
│               └── research/       # High-level research workflows
│                   ├── loader.py
│                   ├── runner.py
│                   ├── strategy.py # SMA Crossover reference
│                   ├── registry.py # Research run registry (DuckDB)
│                   ├── report.py   # JSON report generation
│                   ├── walkforward.py
│                   └── errors.py
├── apps/
│   └── web/                        # React frontend
│       ├── src/
│       │   ├── main.tsx
│       │   ├── App.tsx
│       │   ├── api/                # API client & types
│       │   ├── components/
│       │   │   ├── ui/             # Reusable UI primitives
│       │   │   ├── layout/         # Layout components
│       │   │   └── pages/          # Page components
│       │   │       ├── Overview.tsx
│       │   │       ├── RunDetail.tsx
│       │   │       ├── CompareExperiments.tsx
│       │   │       ├── RunBacktest.tsx
│       │   │       ├── ResearchRuns.tsx
│       │   │       └── MarketData.tsx
│       │   ├── lib/                # Utilities
│       │   └── vite-env.d.ts
│       ├── package.json
│       ├── tsconfig.json
│       └── vite.config.ts
├── tests/
│   └── unit/                       # 400+ unit tests
│       ├── data/
│       ├── quant/backtest/
│       └── examples/
├── examples/                       # CLI entry points
│   ├── binance_import.py
│   ├── run_historical_backtest.py
│   ├── run_walk_forward.py
│   ├── list_research_runs.py
│   └── compare_research_runs.py
├── docs/
│   └── architecture.md
├── pyproject.toml
├── AGENTS.md
└── README.md
```

---

## Data Layer

### Parquet Datasets
- **Immutable versioning**: Each dataset partition uses `v={content_sha256[:16]}` — content changes produce new versions, old versions preserved
- **Content addressing**: Three identifiers maintained per dataset
  - `file_sha256` — physical Parquet file hash
  - `content_sha256` — canonical logical data representation hash
  - `dataset_id` — stable identifier derived from symbol, timeframe, range, and content
- **Manifest-last commit semantics**: Manifest written after data, never overwritten
- **Concurrent-safe**: Platform-appropriate file locking (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX)

### DuckDB Catalog
- Registers OHLCV and funding datasets with metadata (row counts, time ranges, versions)
- Enables analytical SQL queries across partitions
- Powers dataset listing, loading, and frontend Market Data page

### Data Types
- **OHLCV**: Open, High, Low, Close, Volume, Close Time, Trade Count — validated for chronology, duplicates, gaps, OHLC relationships, non-negative volume
- **Funding Rate**: Funding rate, mark price, funding timestamp — aligned to candle boundaries per timing policy

### Financial Precision
- Exchange constraints (tick size, step size, min/max quantity, min notional, contract size) use `decimal.Decimal`
- Parquet representation: `decimal128(38, 18)`
- Binary `float64` never used for lot/tick validation

### Instrument Identity
- `BTC/USDT:USDT` → `exchange_base_unit="BTC"`, `underlying_token="BTC"`, `multiplier=1`
- `1000PEPE/USDT:USDT` → `exchange_base_unit="1000PEPE"`, `underlying_token="PEPE"`, `multiplier=1000`
- Prices/volumes stored **unscaled** as quoted by exchange
- Legacy aliases (`BTCUSDT`, `PEPEUSDT`) require explicit provenance — no silent mapping

### Current Data Coverage
Limited to a few symbols and timeframes ingested during development. Historical multi-asset coverage is actively being expanded.

---

## Backtesting & Research

### Launching Backtests
```bash
# Via CLI (from project root)
python examples/run_historical_backtest.py \
  --symbol BTC_USDT_USDT \
  --tf-minutes 60 \
  --dataset-id <dataset_id> \
  --strategy sma_crossover \
  --quantity 0.01 \
  --stop-loss-pct 2.0 \
  --take-profit-pct 4.0 \
  --fast-window 5 \
  --slow-window 20
```

Or via API:
```
POST /runs/backtest
```

### Walk-Forward Validation
```bash
python examples/run_walk_forward.py \
  --symbol BTC_USDT_USDT \
  --tf-minutes 60 \
  --dataset-id <dataset_id> \
  --lookback-days 60 \
  --test-days 30 \
  --step-days 30
```

### Execution Simulation
- Next-candle open execution (no look-ahead)
- Stop-loss / take-profit evaluated at candle high/low
- Adverse gap handling: stop fills at open, take-profit does not fill on gap
- Fee deduction from wallet balance at entry/exit
- Funding payments applied at candle boundaries per timing policy
- Margin enforcement with configurable max utilization

### Results & Reporting
Each run produces:
- JSON report with full trade list, equity curve (per-candle snapshots), metrics
- `report_sha256` for integrity verification
- Registry entry with run metadata and summary metrics
- Deterministic output — identical inputs produce byte-identical reports

> **Important**: A successful backtest execution only means the engine ran without errors. It does **not** imply the strategy is profitable, robust, or suitable for live trading. All results require out-of-sample validation, regime analysis, and independent verification.

---

## Analytics

### Overview Dashboard
- Aggregate statistics: total runs, dataset counts
- Latest run key metrics (net PnL, return %, max drawdown, Sharpe)
- Latest run equity curve chart (Recharts AreaChart)
- Recent runs table with pagination

### Run Detail Page
| Section | Visualization |
|---------|---------------|
| **KPI Cards** | Net PnL, Return %, Final Equity, Max DD, Win Rate, Profit Factor, Sharpe, Sortino, Closed Trades, Winning/Losing, Expectancy |
| **Equity Curve** | Area chart with gradient fill, equity & wallet balance, hover tooltips |
| **Drawdown** | Area chart (negative domain), max drawdown annotation with timestamp |
| **Trade Analytics** | PnL distribution histogram (horizontal bars), win/loss stats, profit factor, expectancy |
| **Trading Costs** | Fees, funding PnL, funding payments count, gross PnL, net PnL breakdown |
| **Closed Trades** | Full table: entry/exit time, side, prices, quantity, gross/net PnL, fees, funding PnL, exit reason |
| **Open Position** | Mark price, unrealized PnL, funding PnL, entry time (when applicable) |

### Experiment Comparison
- Select 2–10 runs from paginated, filterable run list
- Side-by-side metric table with compatibility badges
- Configuration difference breakdown
- Metric-level comparability with reasoning
- Warnings for conditional comparability

---

## Getting Started

### Prerequisites
- Python ≥3.12,<3.13
- Node.js ≥18 (for frontend)
- uv (Python package manager) — recommended, or pip
- Git

### Backend Setup
```powershell
# Clone and enter
cd VexoraLab

# Create virtual environment and install dependencies
uv venv
uv pip install -e ".[dev]"

# Or with pip
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

### Frontend Setup
```powershell
cd apps\web
npm install
```

### Environment Variables
Create `.env` in project root (not committed):
```env
# Optional: Binance API credentials for data ingestion
BINANCE_API_KEY=your_key
BINANCE_API_SECRET=your_secret

# Frontend API base (defaults to /api via Vite proxy)
VITE_API_BASE=/api
```

### Running Tests
```powershell
# Backend tests (400+ unit tests)
cd VexoraLab
.venv\Scripts\python -m pytest tests/ -v

# Frontend typecheck
cd apps\web
npm run typecheck

# Frontend build
npm run build
```

### Development Servers
```powershell
# Backend (FastAPI on 127.0.0.1:8000)
cd VexoraLab
.venv\Scripts\uvicorn vexora.api.main:app --reload --port 8000

# Frontend (Vite on 127.0.0.1:5173, proxied to backend)
cd apps\web
npm run dev
```

---

## API Reference

Base path: `/api`

| Group | Endpoints | Description |
|-------|-----------|-------------|
| **Health** | `GET /health` | Service health check |
| **Overview** | `GET /overview` | Dashboard summary: run counts, latest run metrics, equity curve data |
| **Datasets** | `GET /datasets` | List registered OHLCV and funding datasets with metadata |
| **Runs** | `GET /runs` | Paginated, filterable list of research runs |
| | `GET /runs/{run_id}` | Full run detail: config, trades, equity curve, metrics, report |
| **Backtest** | `POST /runs/backtest` | Launch new historical backtest |
| **Walk-Forward** | `POST /runs/walk-forward` | Launch walk-forward validation |
| **Comparison** | `POST /runs/compare` | Compare 2–10 runs with compatibility assessment |

All endpoints return JSON. Error responses follow `{ "error": "...", "message": "..." }` format.

---

## Project Roadmap

| Status | Milestone |
|--------|-----------|
| ✅ | Core data catalog and immutable Parquet storage |
| ✅ | Deterministic backtesting engine with cost/funding modeling |
| ✅ | Research run registry and JSON reporting |
| ✅ | Experiment comparison with compatibility assessment |
| ✅ | Initial visual analytics dashboard (Overview, Run Detail, Compare) |
| 🔄 | Expanded historical multi-asset data coverage |
| 🔄 | Historical signal and execution integration (Finanse Bot archive) |
| ⏳ | Unified Signal Research Engine |
| ⏳ | ML feature/label research workflows |
| ⏳ | Advanced walk-forward robustness and regime analysis |
| ⏳ | Production readiness (auth, deployment, monitoring, CI/CD) |

---

## Current Limitations

- **Active development**: APIs, schemas, and UI may change without notice
- **Limited historical data**: Only a handful of symbols/timeframes ingested so far
- **No authentication/authorization**: API is open locally; not suitable for multi-user or production deployment
- **No CI/CD pipeline**: Testing and builds run locally only
- **Research modules evolving**: Signal generation, ML workflows, and advanced validation are in progress
- **Backtest results ≠ future performance**: All simulations use historical data with simplifying assumptions (slippage models, fee structures, funding timing). Real trading involves additional risks (latency, partial fills, market impact, regulatory constraints) not modeled here.

---

## Development Principles

1. **Reproducibility** — Every experiment is fully configured, versioned, and re-runnable with identical outputs
2. **Data Integrity** — Immutable storage, content addressing, manifest-last commits, no silent overwrites
3. **Explicit Configuration** — No hidden defaults; all strategy, cost, and portfolio parameters declared in run metadata
4. **Realistic Execution Assumptions** — Fees, slippage, funding, margin modeled explicitly; no frictionless fantasies
5. **Temporal Separation** — Training/validation windows strictly separated; walk-forward enforces chronological order
6. **Look-Ahead Prevention** — Signals evaluated on closed candles only; execution on next open; funding at boundaries
7. **Transparent Reporting** — All metrics, trades, equity curves, and configuration differences exposed; no cherry-picking

---

## License

There is no `LICENSE` file in this repository and no license classifier in `pyproject.toml`. **Do not assume any license applies.** All rights reserved unless explicitly stated otherwise.

---

*VexoraLab — Quantitative research infrastructure for systematic strategies.*