"""Runnable CLI example: historical research backtest workflow.

Phase 1.0 — Task 1.4: Historical Research Pipeline.
(Extended in Task 1.6: Execution Diagnostics & Realistic Position Sizing.)
(Extended in Task 1.7: Explicit dataset selection.)
(Extended in Task 1.8: Funding Rate Data & Backtest Accounting.)

Usage
-----
    python examples/run_historical_backtest.py [SYMBOL] [TF_MINUTES] [START_UTC] [END_UTC] [--quantity Q] [--output-dir DIR] [--dataset-id ID] [--funding-dataset-id ID]

Example target
--------------
    BTC/USDT:USDT 1h — previous year, quantity 0.001

    python examples/run_historical_backtest.py BTC/USDT:USDT 60 --quantity 0.001 --output-dir reports/demo

This script is READ-ONLY with respect to historical data: it lists datasets
already registered in the DuckDB catalog, selects the requested symbol /
timeframe, runs the backtest through BacktestEngine, computes performance
analytics, and writes a deterministic JSON report to ``./reports``.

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
from vexora.quant.backtest.research import (
    AmbiguousDatasetError,
    DatasetNotFoundError,
    SMACrossoverStrategy,
    build_research_report,
    export_report,
    run_historical_backtest,
)

_DEFAULT_SYMBOL = "BTC/USDT:USDT"
_DEFAULT_TF = 60
_DEFAULT_QUANTITY = 0.001
_DEFAULT_OUTPUT_DIR = Path("reports")


def _parse_utc(value: str | None) -> datetime.datetime | None:
    if value is None:
        return None
    dt = datetime.datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a historical research backtest and export a JSON report."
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
        help="Inclusive start UTC (ISO-8601, e.g. 2026-11-26T00:00:00Z)",
    )
    parser.add_argument(
        "end_utc",
        nargs="?",
        default=None,
        help="Exclusive end UTC (ISO-8601)",
    )
    parser.add_argument(
        "--quantity",
        type=float,
        default=_DEFAULT_QUANTITY,
        help="Order quantity per signal (default: 0.001)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=_DEFAULT_OUTPUT_DIR,
        help="Output directory for the JSON report (default: reports)",
    )
    parser.add_argument(
        "--dataset-id",
        type=str,
        default=None,
        help=(
            "Exact registered dataset_id to use. If omitted and multiple "
            "datasets match the symbol/timeframe, an ambiguity error is shown."
        ),
    )
    parser.add_argument(
        "--funding-dataset-id",
        type=str,
        default=None,
        help=(
            "Exact registered funding dataset_id for settlement accounting. "
            "If omitted, no funding is applied."
        ),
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

    cost_config = TradingCostConfig(taker_fee_rate=0.0004, slippage_rate=0.0005)
    portfolio_config = PortfolioConfig(initial_balance=1000.0, leverage=1.0)

    try:
        result = run_historical_backtest(
            symbol=args.symbol,
            tf_minutes=args.tf_minutes,
            strategy=strategy,
            start_utc=start_utc,
            end_utc=end_utc,
            dataset_id=args.dataset_id,
            funding_dataset_id=args.funding_dataset_id,
            cost_config=cost_config,
            portfolio_config=portfolio_config,
        )
    except (DatasetNotFoundError, AmbiguousDatasetError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    m = result.performance_metrics
    diag = result.report.get("execution_diagnostics", {})
    fund = m if hasattr(m, 'total_funding_pnl') else None
    print(f"Signals generated: {diag.get('total_signals_generated', len(result.signals))}")
    print(f"Accepted signals:  {diag.get('accepted_signals', 0)}")
    print(f"Rejected signals:  {diag.get('rejected_signals', 0)}")
    print(f"Unfilled signals:  {diag.get('unfilled_signals', 0)}")
    print(f"Executed trades:   {diag.get('executed_trades', m.closed_trades)}")
    print(f"Open position:     {diag.get('open_position', False)}")
    if diag.get("rejection_reasons"):
        print(f"Rejection reasons: {diag['rejection_reasons']}")
    print(f"Total net PnL:     {m.total_net_pnl:.4f} ({m.total_return_pct:.2f}%)")
    print(f"Total fees:        {m.total_fees:.4f}")
    print(f"Total funding PnL: {m.total_funding_pnl:.4f}")
    print(f"Funding payments:  {m.funding_payments_count}")
    print(f"Cost config:       fee={cost_config.taker_fee_rate}, slippage={cost_config.slippage_rate}")
    print(f"Max drawdown:      {m.max_drawdown_absolute:.4f} ({m.max_drawdown_pct:.2f}%)")
    if m.sharpe_ratio is not None:
        print(f"Sharpe:            {m.sharpe_ratio:.4f}")
    if m.sortino_ratio is not None:
        print(f"Sortino:           {m.sortino_ratio:.4f}")

    # Export deterministic JSON report.
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = build_research_report(
        result.report,
        dataset_id=result.dataset_id,
        strategy_parameters=result.strategy_parameters,
        symbol=result.symbol,
        timeframe_minutes=result.tf_minutes,
        cost_config=result.cost_config,
        portfolio_config=result.portfolio_config,
        funding_dataset_id=result.funding_dataset_id,
    )
    path = export_report(report, output_dir=args.output_dir)
    print(f"Report written to: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
