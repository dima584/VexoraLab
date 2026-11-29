"""Runnable CLI example: walk-forward validation backtest.

Phase 1.0 — Task 1.9: Walk-Forward Validation Engine.

Usage
-----
    python examples/run_walk_forward.py [SYMBOL] [TF_MINUTES] [START_UTC] [END_UTC] \\
        [--dataset-id ID] [--funding-dataset-id ID] \\
        [--lookback-days DAYS] [--test-days DAYS] [--step-days DAYS] \\
        [--quantity Q] [--output-dir DIR]

Example target
--------------
    BTC/USDT:USDT 1h — 6-month walk-forward, 60/30/30 configuration

    python examples/run_walk_forward.py BTC/USDT:USDT 60 \\
        --dataset-id 98cadafddd20ca0903409f2a01fac8cfd39c9b799ed98398948fef51eb30f8b1 \\
        --funding-dataset-id 11f0a7fc143b7b68a379ca9c76c686d625b9003991fd4be8a006b743a24c2a14 \\
        --lookback-days 60 --test-days 30 --step-days 30 --quantity 0.001 \\
        --output-dir reports/walk_forward_6m

This script is READ-ONLY with respect to historical data: it lists datasets
already registered in the DuckDB catalog, selects the requested symbol /
timeframe, runs walk-forward validation through BacktestEngine, computes
performance analytics per fold, and writes a deterministic JSON report.

No ML, no optimization, no parameter tuning — this is rolling out-of-sample
evaluation of a fixed SMA Crossover strategy.

If no dataset is registered for the requested symbol/timeframe, it prints a
clear, actionable error and exits non-zero. It never generates fake
production data and never calls an external API.
"""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

from vexora.data.catalog import DatasetCatalog

from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig
from vexora.quant.backtest.research.strategy import SMACrossoverStrategy
from vexora.quant.backtest.research.walkforward import (
    WalkForwardConfig,
    run_walk_forward,
)
from vexora.quant.backtest.research.report import export_report

_DEFAULT_SYMBOL = "BTC/USDT:USDT"
_DEFAULT_TF = 60
_DEFAULT_QUANTITY = 0.001
_DEFAULT_OUTPUT_DIR = Path("reports")
_DEFAULT_LOOKBACK_DAYS = 60
_DEFAULT_TEST_DAYS = 30
_DEFAULT_STEP_DAYS = 30


def _parse_utc(value: str | None) -> datetime.datetime | None:
    if value is None:
        return None
    dt = datetime.datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a walk-forward validation backtest and export a JSON report."
    )
    parser.add_argument(
        "symbol",
        nargs="?",
        default=_DEFAULT_SYMBOL,
        help="Vexora canonical symbol (e.g. BTC/USDT:USDT)",
    )
    parser.add_argument(
        "tf_minutes",
        nargs="?",
        type=int,
        default=_DEFAULT_TF,
        help="Candle timeframe in minutes (e.g. 60)",
    )
    parser.add_argument(
        "start_utc",
        nargs="?",
        default=None,
        help="Inclusive start UTC (ISO-8601, e.g. 2026-05-29T00:00:00Z)",
    )
    parser.add_argument(
        "end_utc",
        nargs="?",
        default=None,
        help="Exclusive end UTC (ISO-8601)",
    )
    parser.add_argument(
        "--dataset-id",
        type=str,
        default=None,
        help="Exact registered OHLCV dataset_id to use.",
    )
    parser.add_argument(
        "--funding-dataset-id",
        type=str,
        default=None,
        help="Exact registered funding dataset_id for settlement accounting.",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=_DEFAULT_LOOKBACK_DAYS,
        help="Historical context window in days (default: 60).",
    )
    parser.add_argument(
        "--test-days",
        type=int,
        default=_DEFAULT_TEST_DAYS,
        help="Out-of-sample test window in days (default: 30).",
    )
    parser.add_argument(
        "--step-days",
        type=int,
        default=_DEFAULT_STEP_DAYS,
        help="Rolling step duration in days (default: 30).",
    )
    parser.add_argument(
        "--quantity",
        type=float,
        default=_DEFAULT_QUANTITY,
        help="Order quantity per signal (default: 0.001).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=_DEFAULT_OUTPUT_DIR,
        help="Output directory for the JSON report (default: reports).",
    )
    args = parser.parse_args(argv)

    # Parse and validate the date range.
    start_utc = _parse_utc(args.start_utc)
    end_utc = _parse_utc(args.end_utc)
    if start_utc is not None and end_utc is not None and start_utc >= end_utc:
        print(
            f"ERROR: start_utc {start_utc.isoformat()} must be before "
            f"end_utc {end_utc.isoformat()}",
            file=sys.stderr,
        )
        return 2

    catalog = DatasetCatalog()
    try:
        datasets = catalog.list_datasets()
    finally:
        catalog.close()

    # Find registered datasets matching the request.
    matches = [
        d
        for d in datasets
        if d["symbol"] == args.symbol and d["tf_minutes"] == args.tf_minutes
    ]
    if not matches:
        print(
            f"ERROR: No registered dataset for symbol={args.symbol!r} "
            f"tf_minutes={args.tf_minutes}.",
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

    # Resolve the dataset to use.
    if args.dataset_id is not None:
        exact = [d for d in matches if d["dataset_id"] == args.dataset_id]
        if not exact:
            ids = ", ".join(d["dataset_id"][:12] for d in matches)
            print(
                f"ERROR: No registered dataset with dataset_id={args.dataset_id!r} "
                f"for symbol={args.symbol!r} tf_minutes={args.tf_minutes}. "
                f"Available IDs: {ids}.",
                file=sys.stderr,
            )
            return 2
        dataset = exact[0]
    else:
        if len(matches) > 1:
            ids = ", ".join(d["dataset_id"][:12] for d in matches)
            print(
                f"ERROR: Multiple datasets registered for "
                f"symbol={args.symbol!r} tf_minutes={args.tf_minutes}: {ids}. "
                "Provide --dataset-id to select a specific version.",
                file=sys.stderr,
            )
            return 2
        dataset = matches[0]

    print(
        f"Using dataset {dataset['dataset_id']} "
        f"({dataset['symbol']} {dataset['tf_minutes']}m, "
        f"{dataset['row_count']} rows, "
        f"{dataset['first_open_utc']} -> {dataset['last_open_utc']})"
    )

    if args.funding_dataset_id is not None:
        print(f"Funding dataset: {args.funding_dataset_id}")

    strategy = SMACrossoverStrategy(
        symbol=args.symbol,
        fast_window=5,
        slow_window=10,
        quantity=args.quantity,
        stop_loss_pct=0.05,
        take_profit_pct=0.10,
    )

    config = WalkForwardConfig(
        dataset_id=dataset["dataset_id"],
        symbol=args.symbol,
        tf_minutes=args.tf_minutes,
        lookback_days=args.lookback_days,
        test_days=args.test_days,
        step_days=args.step_days,
        initial_balance=1000.0,
        leverage=1.0,
        max_margin_utilization=0.60,
        strategy=strategy,
        cost_config=TradingCostConfig(taker_fee_rate=0.0004, slippage_rate=0.0005),
        portfolio_config=PortfolioConfig(
            initial_balance=1000.0,
            leverage=1.0,
            max_margin_utilization=0.60,
        ),
        funding_dataset_id=args.funding_dataset_id,
    )

    try:
        result = run_walk_forward(config=config, catalog=catalog)
    except Exception as exc:
        print(f"ERROR: Walk-forward backtest failed: {exc}", file=sys.stderr)
        return 1

    # Print summary
    agg = result.report["aggregate"]
    print(f"Folds: {agg['num_folds']}")
    print(f"Profitable folds: {agg['profitable_folds']}")
    print(f"Losing folds: {agg['losing_folds']}")
    print(f"Average fold return: {agg['average_fold_return']:.4f}%")
    print(f"Median fold return: {agg['median_fold_return']:.4f}%")
    print(f"Sum of fold net PnL: {agg['sum_fold_net_pnl']:.4f}")
    print(f"Average drawdown: {agg['average_drawdown']:.4f}")
    print(f"Average closed trades per fold: {agg['average_closed_trades_per_fold']:.2f}")
    print(f"Best fold: {agg['best_fold']} ({agg['best_fold_net_pnl']:.4f})")
    print(f"Worst fold: {agg['worst_fold']} ({agg['worst_fold_net_pnl']:.4f})")

    # Export deterministic JSON report.
    args.output_dir.mkdir(parents=True, exist_ok=True)
    path = export_report(result.report, output_dir=args.output_dir)
    print(f"Report written to: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
