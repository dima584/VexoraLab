"""Trade models for the deterministic event-driven execution core.

Phase 1.0 — Tasks 1.1 & 1.2: Execution Core + Trading Costs.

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
    """A realized (closed) trade.

    Prices recorded are the *actual slipped fill prices* (entry_price /
    exit_price), which is what gross PnL is computed from. The pre-slippage
    reference prices are recorded separately. Fees are charged per side.
    Leverage is not applied to PnL.

    ``net_pnl`` = gross_pnl - entry_fee - exit_fee + funding_pnl.
    """

    symbol: str
    side: TradeSide
    entry_price: float
    exit_price: float
    quantity: float
    entry_timestamp_utc: datetime.datetime
    exit_timestamp_utc: datetime.datetime
    exit_reason: ExitReason
    gross_pnl: float
    # Pre-slippage reference prices (candle open for entry; stop/target/open
    # for exit).
    reference_entry_price: float
    reference_exit_price: float
    # Actual slipped fill prices (entry_price / exit_price mirror these).
    actual_entry_price: float
    actual_exit_price: float
    # Fees charged per executed side.
    entry_fee: float
    exit_fee: float
    total_fees: float
    # Net PnL = gross PnL - entry fee - exit fee + funding_pnl.
    net_pnl: float
    # Funding PnL attributable to this trade (settled while the position
    # was open, before exit).
    funding_pnl: float = 0.0

    @property
    def realized_pnl(self) -> float:
        return self.gross_pnl


@dataclass(frozen=True)
class OpenPosition:
    """An open position at the end of available data (unrealized, never
    silently closed).

    ``unrealized_pnl`` includes both mark-to-market PnL and accumulated
    funding PnL.
    """

    position: Position
    mark_price: float
    mark_timestamp_utc: datetime.datetime
    unrealized_pnl: float
    # Accumulated funding PnL while the position was open.
    funding_pnl: float = 0.0
    # Number of funding payments applied to this position.
    funding_payments_count: int = 0


@dataclass(frozen=True)
class RejectedSignal:
    """A signal that was not executed, with an explicit reason."""

    signal: TradeSignal
    reason: str


@dataclass(frozen=True)
class EquitySnapshot:
    """Immutable equity snapshot at a point in time.

    Parameters
    ----------
    timestamp_utc : datetime.datetime
        Snapshot time (UTC-aware).
    wallet_balance : float
        Cash wallet balance (fees deducted, margin reserved but not
        deducted).
    equity : float
        Wallet balance + unrealized PnL (including accumulated funding).
    realized_pnl : float
        Cumulative realized net PnL.
    unrealized_pnl : float
        Unrealized PnL on the open position marked at the last close
        (including accumulated funding).
    used_margin : float
        Initial margin currently reserved.
    available_margin : float
        Equity - used margin.
    cumulative_fees : float
        Cumulative fees paid to date.
    cumulative_funding_pnl : float
        Cumulative funding PnL paid/received to date.
    """

    timestamp_utc: datetime.datetime
    wallet_balance: float
    equity: float
    realized_pnl: float
    unrealized_pnl: float
    used_margin: float
    available_margin: float
    cumulative_fees: float
    cumulative_funding_pnl: float = 0.0


@dataclass(frozen=True)
class BacktestResult:
    """Deterministic simulation outcome."""

    symbol: str
    candles_processed: int
    trades: tuple[ExecutedTrade, ...]
    open_position: OpenPosition | None
    rejected_signals: tuple[RejectedSignal, ...]
    unfilled_signals: tuple[TradeSignal, ...]
    total_realized_pnl: float
    total_net_pnl: float
    total_fees: float
    equity_curve: tuple[EquitySnapshot, ...]
    final_wallet_balance: float
    final_equity: float
    final_used_margin: float
    final_available_margin: float
    # Cumulative funding PnL across all settled positions.
    total_funding_pnl: float = 0.0
    # Number of funding payments applied.
    funding_payments_count: int = 0
    # Realized gross PnL (sum of closed trade gross PnL, before fees/funding).
    # None when not explicitly set (e.g. results constructed manually).
    realized_gross_pnl: float | None = None
    # Unrealized gross PnL (mark-to-market of open position, before funding).
    # None when not explicitly set (e.g. results constructed manually).
    unrealized_gross_pnl: float | None = None
    # Realized net PnL (sum of closed trade net_pnl, after fees + funding).
    # None when not explicitly set (e.g. results constructed manually).
    realized_net_pnl: float | None = None

    @property
    def trade_count(self) -> int:
        return len(self.trades)
