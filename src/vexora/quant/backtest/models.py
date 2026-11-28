"""Trade models for the deterministic event-driven execution core.

Phase 1.0 — Task 1.1: Execution Core.

All models are immutable dataclasses. Timestamps are UTC-aware datetimes.
Prices and quantities are plain real numbers (float), consistent with the
OHLCVRow contract in vexora.data.contracts.
"""

from __future__ import annotations

import datetime
import math
from dataclasses import dataclass
from enum import Enum


class TradeSide(Enum):
    """Direction of a trade."""

    LONG = "LONG"
    SHORT = "SHORT"


class ExitReason(Enum):
    """Reason an open position was closed."""

    STOP_LOSS = "STOP_LOSS"
    TAKE_PROFIT = "TAKE_PROFIT"


@dataclass(frozen=True)
class TradeSignal:
    """A trading signal with attached risk levels.

    Parameters
    ----------
    symbol : str
        Canonical instrument symbol (e.g. "BTC/USDT:USDT").
    timestamp_utc : datetime.datetime
        Signal generation time. Must be timezone-aware; stored as UTC.
    side : TradeSide
        Trade direction.
    stop_loss : float
        Stop-loss price. Must be positive and finite.
    take_profit : float
        Take-profit price. Must be positive and finite.
    quantity : float
        Order quantity. Must be positive and finite.

    Validation rules
    ----------------
    * timestamp must be timezone-aware (naive timestamps are rejected)
    * prices and quantity must be positive, real and finite
    * LONG: stop_loss < take_profit
    * SHORT: stop_loss > take_profit
    """

    symbol: str
    timestamp_utc: datetime.datetime
    side: TradeSide
    stop_loss: float
    take_profit: float
    quantity: float

    def __post_init__(self) -> None:
        if self.timestamp_utc.tzinfo is None:
            raise ValueError("TradeSignal.timestamp_utc must be timezone-aware")
        object.__setattr__(
            self,
            "timestamp_utc",
            self.timestamp_utc.astimezone(datetime.timezone.utc),
        )
        for field_name, value in (
            ("stop_loss", self.stop_loss),
            ("take_profit", self.take_profit),
            ("quantity", self.quantity),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"TradeSignal.{field_name} must be a real number")
            if not math.isfinite(value):  # type: ignore[arg-type]
                raise ValueError(f"TradeSignal.{field_name} must be finite")
            if value <= 0:  # type: ignore[operator]
                raise ValueError(f"TradeSignal.{field_name} must be positive")
        if self.side == TradeSide.LONG:
            if not self.stop_loss < self.take_profit:
                raise ValueError("LONG signal requires stop_loss < take_profit")
        else:
            if not self.stop_loss > self.take_profit:
                raise ValueError("SHORT signal requires stop_loss > take_profit")


@dataclass(frozen=True)
class Position:
    """An open position (at most one per symbol)."""

    symbol: str
    side: TradeSide
    entry_price: float
    quantity: float
    entry_timestamp_utc: datetime.datetime


@dataclass(frozen=True)
class ExecutedTrade:
    """A realized (closed) trade. gross_pnl is the realized PnL before fees."""

    symbol: str
    side: TradeSide
    entry_price: float
    exit_price: float
    quantity: float
    entry_timestamp_utc: datetime.datetime
    exit_timestamp_utc: datetime.datetime
    exit_reason: ExitReason
    gross_pnl: float

    @property
    def realized_pnl(self) -> float:
        return self.gross_pnl


@dataclass(frozen=True)
class OpenPosition:
    """An open position at the end of available data (unrealized, never
    silently closed)."""

    position: Position
    mark_price: float
    mark_timestamp_utc: datetime.datetime
    unrealized_pnl: float


@dataclass(frozen=True)
class BacktestResult:
    """Deterministic simulation outcome."""

    symbol: str
    candles_processed: int
    trades: tuple[ExecutedTrade, ...]
    open_position: OpenPosition | None
    rejected_signals: tuple[TradeSignal, ...]
    unfilled_signals: tuple[TradeSignal, ...]
    total_realized_pnl: float

    @property
    def trade_count(self) -> int:
        return len(self.trades)
