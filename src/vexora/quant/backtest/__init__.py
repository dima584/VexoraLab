"""Backtesting execution core package.

Phase 1.0 — Task 1.1: Execution Core.

Public API
----------
Models: TradeSide, ExitReason, TradeSignal, Position, ExecutedTrade,
        OpenPosition, BacktestResult
Engine: BacktestEngine
Errors: BacktestError, SignalError, DataIntegrityError
"""

from __future__ import annotations

from .engine import BacktestEngine
from .errors import BacktestError, DataIntegrityError, SignalError
from .models import (
    BacktestResult,
    ExecutedTrade,
    ExitReason,
    OpenPosition,
    Position,
    TradeSide,
    TradeSignal,
)

__all__: list[str] = [
    "BacktestEngine",
    "BacktestError",
    "SignalError",
    "DataIntegrityError",
    "BacktestResult",
    "ExecutedTrade",
    "OpenPosition",
    "Position",
    "TradeSide",
    "TradeSignal",
    "ExitReason",
]
