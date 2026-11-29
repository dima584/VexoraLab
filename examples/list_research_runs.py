"""Runnable CLI example: list registered research runs.

Phase 1.0 — Task 1.10: Experiment Registry & Research Comparison.

Usage
-----
    python examples/list_research_runs.py [--run-type backtest] [--symbol BTC/USDT:USDT] [--limit 20]

Lists registered research runs from the Experiment Registry with optional
filtering by run type, symbol, timeframe, strategy, dataset, and date range.
"""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

from vexora.data.catalog import DatasetCatalog

from vexora.quant.backtest.research import (
    ResearchRunRegistry,
    list_runs,
)


def _parse_utc(value: str | None) -> datetime.datetime | None:
    if value is None:
        return None
    dt = datetime.datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="List registered research runs from the Experiment Registry."
    )
    parser.add_argument(
        "--run-type",
        choices=["backtest", "walk_forward"],
        default=None,
        help="Filter by run type (backtest or walk_forward).",
    )
    parser.add_argument(
        "--symbol",
        default=None,
        help="Filter by symbol (e.g. BTC/USDT:USDT).",
    )
    parser.add_argument(
        "--timeframe-minutes",
        type=int,
        default=None,
        help="Filter by timeframe in minutes (e.g. 60).",
    )
    parser.add_argument(
        "--strategy",
        default=None,
        help="Filter by strategy name (e.g. SMA Crossover).",
    )
    parser.add_argument(
        "--ohlcv-dataset-id",
        default=None,
        help="Filter by OHLCV dataset ID.",
    )
    parser.add_argument(
        "--funding-dataset-id",
        default=None,
        help="Filter by funding dataset ID.",
    )
    parser.add_argument(
        "--created-after",
        default=None,
        help="Filter runs created after this UTC timestamp (ISO-8601).",
    )
    parser.add_argument(
        "--created-before",
        default=None,
        help="Filter runs created before this UTC timestamp (ISO-8601).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Maximum number of results to return (default: 50).",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Number of results to skip (for pagination).",
    )
    args = parser.parse_args(argv)

    created_after = _parse_utc(args.created_after)
    created_before = _parse_utc(args.created_before)

    registry = ResearchRunRegistry()
    try:
        runs = registry.list_runs(
            run_type=args.run_type,
            symbol=args.symbol,
            timeframe_minutes=args.timeframe_minutes,
            strategy_name=args.strategy,
            ohlcv_dataset_id=args.ohlcv_dataset_id,
            funding_dataset_id=args.funding_dataset_id,
            created_after=created_after,
            created_before=created_before,
            limit=args.limit,
            offset=args.offset,
        )
    finally:
        registry.close()

    if not runs:
        print("No research runs found matching the criteria.")
        return 0

    print(f"Found {len(runs)} run(s):\n")
    for r in runs:
        print(f"  Run ID:       {r.run_id}")
        print(f"  Type:         {r.run_type}")
        print(f"  Symbol:       {r.symbol}")
        print(f"  Timeframe:    {r.timeframe_minutes}m")
        print(f"  Strategy:     {r.strategy_name}")
        print(f"  Created:      {r.created_at_utc.isoformat()}")
        print(f"  Net PnL:      {r.total_net_pnl:.4f}")
        print(f"  Return:       {r.return_pct:.4f}%" if r.return_pct is not None else "  Return:       N/A")
        print(f"  Max DD:       {r.max_drawdown:.4f}")
        print(f"  Trades:       {r.closed_trades}")
        print(f"  Fees:         {r.total_fees:.4f}")
        print(f"  Funding:      {r.funding_pnl:.4f}")
        print(f"  Report:       {r.report_path}")
        print(f"  SHA-256:      {r.report_sha256[:16]}...")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
