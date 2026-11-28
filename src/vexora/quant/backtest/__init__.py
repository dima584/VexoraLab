"""Backtesting execution core package.

Phase 1.0 — Tasks 1.1, 1.2 & 1.3: Execution Core + Trading Costs / Portfolio
Accounting + Performance Analytics.

Public API
----------
Models: TradeSide, ExitReason, TradeSignal, Position, ExecutedTrade,
        OpenPosition, RejectedSignal, EquitySnapshot, BacktestResult,
        PerformanceMetrics
Config: TradingCostConfig, PortfolioConfig, ZERO_COST_CONFIG,
        DEFAULT_PORTFOLIO_CONFIG
Engine: BacktestEngine
Analytics: calculate_performance, build_backtest_report,
           export_backtest_report_json
Errors: BacktestError, SignalError, DataIntegrityError
"""

from __future__ import annotations

from .analytics import (
    PerformanceMetrics,
    build_backtest_report,
    calculate_performance,
    export_backtest_report_json,
)
from .costs import (
    DEFAULT_PORTFOLIO_CONFIG,
    PortfolioConfig,
    TradingCostConfig,
    ZERO_COST_CONFIG,
)
from .engine import BacktestEngine
from .errors import BacktestError, DataIntegrityError, SignalError
from .models import (
    BacktestResult,
    EquitySnapshot,
    ExecutedTrade,
    ExitReason,
    OpenPosition,
    Position,
    RejectedSignal,
    TradeSide,
    TradeSignal,
)

__all__: list[str] = [
    "BacktestEngine",
    "BacktestError",
    "SignalError",
    "DataIntegrityError",
    "TradingCostConfig",
    "PortfolioConfig",
    "ZERO_COST_CONFIG",
    "DEFAULT_PORTFOLIO_CONFIG",
    "BacktestResult",
    "EquitySnapshot",
    "ExecutedTrade",
    "OpenPosition",
    "Position",
    "RejectedSignal",
    "PerformanceMetrics",
    "TradeSide",
    "TradeSignal",
    "ExitReason",
    "calculate_performance",
    "build_backtest_report",
    "export_backtest_report_json",
]
