"""Backtesting execution core package.

Phase 1.0 — Tasks 1.1 & 1.2: Execution Core + Trading Costs / Portfolio
Accounting.

Public API
----------
Models: TradeSide, ExitReason, TradeSignal, Position, ExecutedTrade,
        OpenPosition, RejectedSignal, EquitySnapshot, BacktestResult
Config: TradingCostConfig, PortfolioConfig, ZERO_COST_CONFIG,
        DEFAULT_PORTFOLIO_CONFIG
Engine: BacktestEngine
Errors: BacktestError, SignalError, DataIntegrityError
"""

from __future__ import annotations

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
    "TradeSide",
    "TradeSignal",
    "ExitReason",
]
