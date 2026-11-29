"""Runnable example: historical research backtest workflow.

Phase 1.0 — Task 1.4: Historical Research Pipeline.

Usage
-----
    python examples/run_historical_backtest.py [SYMBOL] [TF_MINUTES] [START_UTC] [END_UTC]

Example
-------
    python examples/run_historical_backtest.py BTC/USDT:USDT 60

This script is READ-ONLY with respect to historical data: it lists datasets
already registered in the DuckDB catalog, selects the requested symbol /
timeframe, runs the backtest through BacktestEngine, computes performance
analytics, and writes a deterministic JSON report to ``./reports``.

If no dataset is registered for the requested symbol/timeframe, it prints a
clear, actionable error and exits non-zero. It never generates fake
production data and never calls an external API.
"""

from __future__ import annotations

import datetime
import sys
from pathlib import Path

from vexora.data.catalog import DatasetCatalog

from vexora.quant.backtest import ZERO_COST_CONFIG
from vexora.quant.backtest.costs import TradingCostConfig, PortfolioConfig
from vexora.quant.backtest.research import (
    DatasetNotFoundError,
    SMACrossoverStrategy,
    build_research_report,
    export_report,
    run_historical_backtest,
)

_DEFAULT_SYMBOL = "BTC/USDT:USDT"
_DEFAULT_TF = 60
_OUTPUT_DIR = Path("reports")


def _parse_utc(value: str | None) -> datetime.datetime | None:
    if value is None:
        return None
    dt = datetime.datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    symbol = argv[0] if len(argv) > 0 else _DEFAULT_SYMBOL
    tf_minutes = int(argv[1]) if len(argv) > 1 else _DEFAULT_TF
    start_utc = _parse_utc(argv[2]) if len(argv) > 2 else None
    end_utc = _parse_utc(argv[3]) if len(argv) > 3 else None

    catalog = DatasetCatalog()
    try:
        datasets = catalog.list_datasets()
    finally:
        catalog.close()

    # Find a registered dataset matching the request.
    matches = [
        d
        for d in datasets
        if d["symbol"] == symbol and d["tf_minutes"] == tf_minutes
    ]
    if not matches:
        print(
            f"ERROR: No registered dataset for symbol={symbol!r} "
            f"tf_minutes={tf_minutes}.",
            file=sys.stderr,
        )
        print(
            "To proceed, store a validated Parquet dataset and register it:\n"
            "  1. Build OHLCVRow objects (synthetic or from your own source).\n"
            "  2. store_ohlcv(rows, symbol, tf_minutes)  → partition + version\n"
            "  3. write_manifest(...)                       → manifest.json\n"
            "  4. DatasetCatalog().register_dataset(manifest_path)\n"
            "No historical candles are fabricated by this script.",
            file=sys.stderr,
        )
        return 2

    # Use the first matching registered dataset.
    dataset = matches[0]
    print(
        f"Using dataset {dataset['dataset_id']} "
        f"({dataset['symbol']} {dataset['tf_minutes']}m, "
        f"{dataset['row_count']} rows, "
        f"{dataset['first_open_utc']} → {dataset['last_open_utc']})"
    )

    strategy = SMACrossoverStrategy(
        symbol=symbol,
        fast_window=5,
        slow_window=10,
        quantity=1.0,
        stop_loss_pct=0.05,
        take_profit_pct=0.10,
    )

    try:
        result = run_historical_backtest(
            symbol=symbol,
            tf_minutes=tf_minutes,
            strategy=strategy,
            start_utc=start_utc,
            end_utc=end_utc,
            cost_config=ZERO_COST_CONFIG,
            portfolio_config=PortfolioConfig(initial_balance=1000.0, leverage=1.0),
        )
    except DatasetNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    m = result.performance_metrics
    print(f"Signals generated: {len(result.signals)}")
    print(f"Closed trades: {m.closed_trades}")
    print(f"Total net PnL: {m.total_net_pnl:.4f} ({m.total_return_pct:.2f}%)")
    print(f"Total fees: {m.total_fees:.4f}")
    print(f"Max drawdown: {m.max_drawdown_absolute:.4f} ({m.max_drawdown_pct:.2f}%)")
    if m.sharpe_ratio is not None:
        print(f"Sharpe: {m.sharpe_ratio:.4f}")
    if m.sortino_ratio is not None:
        print(f"Sortino: {m.sortino_ratio:.4f}")

    # Export deterministic JSON report.
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    report = build_research_report(
        result.report,
        dataset_id=result.dataset_id,
        strategy_parameters=result.strategy_parameters,
        symbol=result.symbol,
        timeframe_minutes=result.tf_minutes,
    )
    path = export_report(report, output_dir=_OUTPUT_DIR)
    print(f"Report written to: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
