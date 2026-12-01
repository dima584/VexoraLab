"""Pydantic schemas for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

All request/response schemas are defined here. The API is a thin layer
over the existing Research Engine — no business logic is duplicated.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


# ----------------------------------------------------------------------
# Base schemas
# ----------------------------------------------------------------------


class ErrorResponse(BaseModel):
    """Standard error response."""

    error: str = Field(..., description="Error category")
    message: str = Field(..., description="Human-readable error message")


class PaginationParams(BaseModel):
    """Common pagination parameters."""

    limit: int = Field(default=50, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


# ----------------------------------------------------------------------
# Health
# ----------------------------------------------------------------------


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = "ok"
    version: str = "1.0.0"


# ----------------------------------------------------------------------
# Overview
# ----------------------------------------------------------------------


class LatestRunSummary(BaseModel):
    """Summary of the latest research run."""

    run_id: str
    run_type: str
    symbol: str
    strategy_name: str
    total_net_pnl: float | None
    total_return_pct: float | None
    created_at_utc: str


class OverviewResponse(BaseModel):
    """Overview dashboard response."""

    run_count: int
    ohlcv_dataset_count: int
    funding_dataset_count: int
    latest_run: LatestRunSummary | None
    latest_run_timestamp: str | None
    selected_metrics: dict[str, float | None]
    recent_runs: list[LatestRunSummary]


# ----------------------------------------------------------------------
# Datasets
# ----------------------------------------------------------------------


class DatasetSummary(BaseModel):
    """Dataset summary for the market data page."""

    dataset_id: str
    symbol: str
    exchange: str
    data_type: str = Field(..., description="ohlcv or funding_rate")
    tf_minutes: int | None = Field(
        None, description="Candle timeframe in minutes (OHLCV only)"
    )
    row_count: int
    first_timestamp_utc: str
    last_timestamp_utc: str
    created_utc: str


class DatasetListResponse(BaseModel):
    """Dataset listing response."""

    datasets: list[DatasetSummary]


# ----------------------------------------------------------------------
# Runs (listing)
# ----------------------------------------------------------------------


class RunSummary(BaseModel):
    """Run summary for listing."""

    run_id: str
    run_type: str
    symbol: str
    strategy_name: str
    strategy_parameters: dict
    total_net_pnl: float | None
    total_return_pct: float | None
    max_drawdown: float | None
    sharpe_ratio: float | None
    closed_trades: int | None
    created_at_utc: str


class RunListResponse(BaseModel):
    """Paginated run listing response."""

    runs: list[RunSummary]
    total: int
    limit: int
    offset: int


# ----------------------------------------------------------------------
# Run detail
# ----------------------------------------------------------------------


class TradeSummary(BaseModel):
    """Individual trade summary for run detail."""

    entry_timestamp_utc: str
    exit_timestamp_utc: str
    side: str
    entry_price: float
    exit_price: float
    quantity: float
    gross_pnl: float
    net_pnl: float
    total_fees: float
    funding_pnl: float
    exit_reason: str


class EquityPoint(BaseModel):
    """Single equity curve point."""

    timestamp_utc: str
    equity: float
    wallet_balance: float
    unrealized_pnl: float
    realized_pnl: float


class OpenPositionSummary(BaseModel):
    """Open position summary for run detail."""

    side: str
    entry_price: float
    quantity: float
    entry_timestamp_utc: str
    mark_price: float
    mark_timestamp_utc: str
    unrealized_pnl: float
    funding_pnl: float
    funding_payments_count: int


class RunDetailResponse(BaseModel):
    """Complete run detail response."""

    run_id: str
    run_type: str
    created_at_utc: str
    symbol: str
    timeframe_minutes: int
    strategy_name: str
    strategy_parameters: dict
    cost_config: dict
    portfolio_config: dict
    funding_dataset_id: str | None
    funding_timing_policy: str | None

    # Results
    initial_balance: float
    final_equity: float
    total_net_pnl: float
    realized_net_pnl: float | None
    total_fees: float
    total_funding_pnl: float
    funding_payments_count: int | None
    closed_trades: int
    win_rate: float | None
    profit_factor: float | None
    expectancy: float | None
    max_drawdown_absolute: float
    max_drawdown_pct: float | None
    sharpe_ratio: float | None
    sortino_ratio: float | None

    # Walk-forward fields (null for plain backtests)
    num_folds: int | None
    profitable_folds: int | None
    losing_folds: int | None
    average_fold_return: float | None
    median_fold_return: float | None
    sum_fold_pnl: float | None

    # Open position (null if flat)
    open_position: OpenPositionSummary | None

    # Trade list
    trades: list[TradeSummary]

    # Equity curve
    equity_curve: list[EquityPoint]

    # Report metadata
    report_path: str | None
    report_sha256: str | None
    report_schema_version: str | None


# ----------------------------------------------------------------------
# Compare
# ----------------------------------------------------------------------


class ComparisonRequest(BaseModel):
    """Request to compare multiple runs."""

    run_ids: list[str] = Field(..., min_length=2, max_length=10)

    @field_validator("run_ids")
    @classmethod
    def _validate_unique_run_ids(cls, v: list[str]) -> list[str]:
        """Reject duplicate run IDs while preserving caller order."""
        seen: set[str] = set()
        duplicates: list[str] = []
        for run_id in v:
            if run_id in seen and run_id not in duplicates:
                duplicates.append(run_id)
            seen.add(run_id)
        if duplicates:
            raise ValueError(
                "run_ids must be unique; duplicate IDs: "
                + ", ".join(repr(d) for d in duplicates)
            )
        return v


class Comparability(str, Enum):
    """Metric- or comparison-level comparability classification."""

    comparable = "comparable"
    conditional = "conditional"
    not_comparable = "not_comparable"


class MetricComparabilityEntry(BaseModel):
    """Comparability classification for a single comparison metric."""

    key: str
    label: str
    comparability: Comparability
    reason: str | None = None


class ConfigDifference(BaseModel):
    """A configuration dimension that differs across the compared runs."""

    dimension: str
    label: str
    values: list[str]


class RunComparisonRow(BaseModel):
    """Single row in a side-by-side comparison."""

    run_id: str
    run_type: str
    symbol: str
    strategy_name: str
    strategy_parameters: dict
    initial_balance: float
    final_equity: float
    total_net_pnl: float | None
    total_return_pct: float | None
    total_fees: float
    total_funding_pnl: float
    closed_trades: int | None
    win_rate: float | None
    profit_factor: float | None
    expectancy: float | None
    max_drawdown: float | None
    max_drawdown_pct: float | None = None
    sharpe_ratio: float | None
    sortino_ratio: float | None
    num_folds: int | None
    profitable_folds: int | None
    losing_folds: int | None
    sum_fold_pnl: float | None
    cost_config: dict = Field(default_factory=dict)
    portfolio_config: dict = Field(default_factory=dict)
    funding_dataset_id: str | None = None


class ComparisonResponse(BaseModel):
    """Comparison response."""

    run_ids: list[str]
    compatible: bool
    incompatibility_notes: list[str]
    runs: list[RunComparisonRow]
    comparison_class: Comparability = Comparability.comparable
    metric_comparability: list[MetricComparabilityEntry] = Field(
        default_factory=list
    )
    warnings: list[str] = Field(default_factory=list)
    differences: list[ConfigDifference] = Field(default_factory=list)
    incompatibility_reasons: list[str] = Field(default_factory=list)


# ----------------------------------------------------------------------
# Backtest launch
# ----------------------------------------------------------------------


class BacktestRequest(BaseModel):
    """Request to launch a backtest."""

    symbol: str = Field(..., description="Canonical Vexora symbol")
    tf_minutes: int = Field(..., ge=1, description="Candle timeframe in minutes")
    dataset_id: str = Field(..., description="Registered OHLCV dataset ID")
    funding_dataset_id: str | None = Field(
        None, description="Optional registered funding dataset ID"
    )
    strategy_name: str = Field(..., description="Strategy name (e.g. SMA Crossover)")
    quantity: float = Field(..., gt=0, description="Order quantity")
    stop_loss_pct: float = Field(..., gt=0, description="Stop-loss percentage")
    take_profit_pct: float = Field(..., gt=0, description="Take-profit percentage")
    fast_window: int = Field(5, ge=1, description="Fast SMA window")
    slow_window: int = Field(10, ge=1, description="Slow SMA window")
    initial_balance: float = Field(1000.0, gt=0, description="Initial wallet balance")
    leverage: float = Field(1.0, gt=0, description="Leverage multiplier")
    max_margin_utilization: float = Field(
        0.60, gt=0, le=1, description="Max margin utilization"
    )
    taker_fee_rate: float = Field(0.0004, ge=0, description="Taker fee rate")
    slippage_rate: float = Field(0.0005, ge=0, description="Slippage rate")

    @field_validator("slow_window")
    @classmethod
    def _validate_slow_window(cls, v: int, info) -> int:
        if "fast_window" in info.data and v <= info.data["fast_window"]:
            raise ValueError("slow_window must be greater than fast_window")
        return v


class BacktestResponse(BaseModel):
    """Backtest launch response."""

    run_id: str
    status: str
    symbol: str
    strategy_name: str
    summary_metrics: dict
    report_path: str | None
    message: str


# ----------------------------------------------------------------------
# Walk-forward launch
# ----------------------------------------------------------------------


class WalkForwardRequest(BaseModel):
    """Request to launch a walk-forward validation."""

    symbol: str = Field(..., description="Canonical Vexora symbol")
    tf_minutes: int = Field(..., ge=1, description="Candle timeframe in minutes")
    dataset_id: str = Field(..., description="Registered OHLCV dataset ID")
    funding_dataset_id: str | None = Field(
        None, description="Optional registered funding dataset ID"
    )
    quantity: float = Field(..., gt=0, description="Order quantity")
    stop_loss_pct: float = Field(..., gt=0, description="Stop-loss percentage")
    take_profit_pct: float = Field(..., gt=0, description="Take-profit percentage")
    fast_window: int = Field(5, ge=1, description="Fast SMA window")
    slow_window: int = Field(10, ge=1, description="Slow SMA window")
    lookback_days: int = Field(60, ge=1, description="Lookback window in days")
    test_days: int = Field(30, ge=1, description="Out-of-sample test window in days")
    step_days: int = Field(30, ge=1, description="Rolling step in days")
    initial_balance: float = Field(1000.0, gt=0, description="Initial wallet balance")
    leverage: float = Field(1.0, gt=0, description="Leverage multiplier")
    max_margin_utilization: float = Field(
        0.60, gt=0, le=1, description="Max margin utilization"
    )
    taker_fee_rate: float = Field(0.0004, ge=0, description="Taker fee rate")
    slippage_rate: float = Field(0.0005, ge=0, description="Slippage rate")

    @field_validator("slow_window")
    @classmethod
    def _validate_slow_window(cls, v: int, info) -> int:
        if "fast_window" in info.data and v <= info.data["fast_window"]:
            raise ValueError("slow_window must be greater than fast_window")
        return v


class WalkForwardResponse(BaseModel):
    """Walk-forward launch response."""

    run_id: str
    status: str
    symbol: str
    strategy_name: str
    num_folds: int
    summary_metrics: dict
    report_path: str | None
    message: str


__all__: list[str] = [
    "ErrorResponse",
    "PaginationParams",
    "HealthResponse",
    "OverviewResponse",
    "LatestRunSummary",
    "DatasetSummary",
    "DatasetListResponse",
    "RunSummary",
    "RunListResponse",
    "TradeSummary",
    "EquityPoint",
    "OpenPositionSummary",
    "RunDetailResponse",
    "ComparisonRequest",
    "RunComparisonRow",
    "ComparisonResponse",
    "Comparability",
    "MetricComparabilityEntry",
    "ConfigDifference",
    "BacktestRequest",
    "BacktestResponse",
    "WalkForwardRequest",
    "WalkForwardResponse",
]
