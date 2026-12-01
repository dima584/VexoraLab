"""Run detail endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Returns the complete stored run record and available research report
information for a single run ID.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from ..deps import get_registry
from ..schemas import (
    EquityPoint,
    OpenPositionSummary,
    RunDetailResponse,
    TradeSummary,
)

router = APIRouter()


@router.get(
    "/runs/{run_id}",
    response_model=RunDetailResponse,
    summary="Get run detail",
    description="Returns the complete stored run record and available "
    "research report information for a single run ID.",
)
async def get_run(run_id: str) -> RunDetailResponse:
    """Get a single research run by ID."""
    registry = get_registry()
    try:
        record = registry.get_run(run_id)
    except Exception:
        registry.close()
        raise

    # Build the response from the registry record
    trades: list[TradeSummary] = []
    equity_curve: list[EquityPoint] = []
    performance_data: dict = {}
    stored_open_position: dict | None = None

    # If we have a report path, load the full report data for trades
    # and equity curve
    report_path = record.report_path
    if report_path:
        path = Path(report_path)
        if path.exists():
            try:
                report_data = json.loads(path.read_text(encoding="utf-8"))
                backtest_report = report_data.get("backtest_report", {})
                raw_performance = backtest_report.get("performance", {})
                if isinstance(raw_performance, dict):
                    performance_data = raw_performance

                raw_open_position = backtest_report.get("open_position")
                if isinstance(raw_open_position, dict):
                    stored_open_position = raw_open_position

                # Trades
                for t in backtest_report.get("trades", []):
                    trades.append(
                        TradeSummary(
                            entry_timestamp_utc=t.get("entry_timestamp_utc", ""),
                            exit_timestamp_utc=t.get("exit_timestamp_utc", ""),
                            side=t.get("side", ""),
                            entry_price=t.get("entry_price", 0.0),
                            exit_price=t.get("exit_price", 0.0),
                            quantity=t.get("quantity", 0.0),
                            gross_pnl=t.get("gross_pnl", 0.0),
                            net_pnl=t.get("net_pnl", 0.0),
                            total_fees=t.get("total_fees", 0.0),
                            funding_pnl=t.get("funding_pnl", 0.0),
                            exit_reason=t.get("exit_reason", ""),
                        )
                    )

                # Equity curve
                for s in backtest_report.get("equity_curve", []):
                    equity_curve.append(
                        EquityPoint(
                            timestamp_utc=s.get("timestamp_utc", ""),
                            equity=s.get("equity", 0.0),
                            wallet_balance=s.get("wallet_balance", 0.0),
                            unrealized_pnl=s.get("unrealized_pnl", 0.0),
                            realized_pnl=s.get("realized_pnl", 0.0),
                        )
                    )
            except (json.JSONDecodeError, OSError):
                # If the report can't be read, return with empty trades/equity
                pass

    # Restore the open position from the canonical report.
    open_position: OpenPositionSummary | None = None
    if stored_open_position is not None:
        required_fields = (
            "side",
            "entry_price",
            "quantity",
            "entry_timestamp_utc",
            "mark_price",
            "mark_timestamp_utc",
            "unrealized_pnl",
            "funding_pnl",
            "funding_payments_count",
        )
        if all(key in stored_open_position for key in required_fields):
            open_position = OpenPositionSummary(
                side=stored_open_position["side"],
                entry_price=stored_open_position["entry_price"],
                quantity=stored_open_position["quantity"],
                entry_timestamp_utc=stored_open_position["entry_timestamp_utc"],
                mark_price=stored_open_position["mark_price"],
                mark_timestamp_utc=stored_open_position["mark_timestamp_utc"],
                unrealized_pnl=stored_open_position["unrealized_pnl"],
                funding_pnl=stored_open_position["funding_pnl"],
                funding_payments_count=stored_open_position["funding_payments_count"],
            )

    return RunDetailResponse(
        run_id=record.run_id,
        run_type=record.run_type,
        created_at_utc=record.created_at_utc.isoformat(),
        symbol=record.symbol,
        timeframe_minutes=record.timeframe_minutes,
        strategy_name=record.strategy_name,
        strategy_parameters=record.strategy_parameters,
        cost_config=record.cost_config,
        portfolio_config=record.portfolio_config,
        funding_dataset_id=record.funding_dataset_id,
        funding_timing_policy=record.funding_timing_policy,
        initial_balance=performance_data.get("initial_balance", record.initial_balance),
        final_equity=performance_data.get("final_equity", record.final_equity),
        total_net_pnl=performance_data.get("total_net_pnl", record.total_net_pnl),
        realized_net_pnl=performance_data.get("realized_net_pnl", record.realized_net_pnl),
        total_fees=performance_data.get("total_fees", record.total_fees),
        total_funding_pnl=performance_data.get("total_funding_pnl", record.funding_pnl),
        funding_payments_count=performance_data.get("funding_payments_count"),
        closed_trades=performance_data.get("closed_trades", record.closed_trades),
        win_rate=performance_data.get("win_rate", record.win_rate),
        profit_factor=performance_data.get("profit_factor", record.profit_factor),
        expectancy=performance_data.get("expectancy", record.expectancy),
        max_drawdown_absolute=performance_data.get(
            "max_drawdown_absolute", record.max_drawdown
        ),
        max_drawdown_pct=performance_data.get("max_drawdown_pct"),
        sharpe_ratio=performance_data.get("sharpe_ratio", record.sharpe_ratio),
        sortino_ratio=performance_data.get("sortino_ratio", record.sortino_ratio),
        num_folds=record.num_folds,
        profitable_folds=record.profitable_folds,
        losing_folds=record.losing_folds,
        average_fold_return=record.avg_fold_return,
        median_fold_return=record.median_fold_return,
        sum_fold_pnl=record.sum_fold_pnl,
        open_position=open_position,
        trades=trades,
        equity_curve=equity_curve,
        report_path=record.report_path or "",
        report_sha256=record.report_sha256,
        report_schema_version=record.report_schema_version,
    )


__all__: list[str] = ["router"]
