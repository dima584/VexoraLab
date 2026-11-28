"""Deterministic, event-driven historical execution core.

Phase 1.0 — Task 1.1: Execution Core.

The engine replays a chronological OHLCV series candle by candle and
executes trade signals without look-ahead:

* A signal is filled at the open of the first candle whose open is at or
  after the signal timestamp — never inside the candle that preceded the
  signal, never inside the signal candle itself.
* Entry price equals the entry candle's open. No fees or slippage (Task 2).
* One active position per symbol; signals arriving while a position is open
  are rejected (no overlapping positions).
* SL/TP are evaluated on every candle while a position is open, including
  the entry candle. When both levels are touched in the same candle, the
  stop loss wins.
* Adverse gaps through a stop fill at the candle open (worse price);
  ordinary intrabar stops fill at the stop price; take profits fill at the
  target price conservatively.
* An open position at the end of the data is reported explicitly as an
  unrealized open position — it is never silently closed.

Input OHLCV rows are never modified. Candles are processed strictly
chronologically; duplicates and out-of-order candles are rejected.
"""

from __future__ import annotations

import datetime
from typing import Sequence

from vexora.data.contracts import OHLCVRow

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

_UTC = datetime.timezone.utc


class _ActivePosition:
    """Mutable internal state of the single active position."""

    __slots__ = (
        "symbol",
        "side",
        "entry_price",
        "quantity",
        "entry_timestamp_utc",
        "stop_loss",
        "take_profit",
    )

    def __init__(
        self,
        *,
        symbol: str,
        side: TradeSide,
        entry_price: float,
        quantity: float,
        entry_timestamp_utc: datetime.datetime,
        stop_loss: float,
        take_profit: float,
    ) -> None:
        self.symbol = symbol
        self.side = side
        self.entry_price = entry_price
        self.quantity = quantity
        self.entry_timestamp_utc = entry_timestamp_utc
        self.stop_loss = stop_loss
        self.take_profit = take_profit


class BacktestEngine:
    """Event-driven execution engine over one chronological OHLCV series."""

    def __init__(self, symbol: str, candles: Sequence[OHLCVRow]) -> None:
        self._symbol = symbol
        if not candles:
            raise DataIntegrityError("backtest engine requires at least one candle")
        previous_open: datetime.datetime | None = None
        for row in candles:
            if row.symbol != symbol:
                raise DataIntegrityError(
                    f"candle symbol {row.symbol!r} does not match engine symbol {symbol!r}"
                )
            if row.open_utc.tzinfo is None:
                raise DataIntegrityError(
                    f"candle at {row.open_utc!r} has a naive open_utc; "
                    "timestamps must be UTC-aware"
                )
            if previous_open is not None and row.open_utc <= previous_open:
                raise DataIntegrityError(
                    "candles must be strictly chronological by open_utc "
                    "(duplicate or out-of-order candle)"
                )
            previous_open = row.open_utc
        # The input sequence is never mutated: rows are referenced read-only.
        self._candles = tuple(candles)
        self._signals: list[TradeSignal] = []

    @property
    def symbol(self) -> str:
        return self._symbol

    def submit_signal(self, signal: TradeSignal) -> None:
        """Queue a signal for execution.

        TradeSignal validates its own prices, timestamp and quantity.
        Raises SignalError if the signal is for a different symbol than the
        engine. Signals are processed in timestamp order during run().
        """
        if not isinstance(signal, TradeSignal):
            raise TypeError("signal must be a TradeSignal instance")
        if signal.symbol != self._symbol:
            raise SignalError(
                f"signal symbol {signal.symbol!r} does not match engine "
                f"symbol {self._symbol!r}"
            )
        self._signals.append(signal)

    def run(self) -> BacktestResult:
        """Run the deterministic simulation and return the result."""
        signals = sorted(self._signals, key=lambda s: s.timestamp_utc)
        position: _ActivePosition | None = None
        trades: list[ExecutedTrade] = []
        rejected: list[TradeSignal] = []

        for candle in self._candles:
            # --- entry: only when flat, next candle open at/after signal ---
            if position is None:
                due = [s for s in signals if s.timestamp_utc <= candle.open_utc]
                if due:
                    entry_signal = due[0]
                    # All other signals due at or before this candle open are
                    # skipped: they arrive while an entry is pending / the
                    # position is opening and must not overlap.
                    signals = [s for s in signals if s.timestamp_utc > candle.open_utc]
                    rejected.extend(due[1:])
                    position = _ActivePosition(
                        symbol=self._symbol,
                        side=entry_signal.side,
                        entry_price=candle.open,
                        quantity=entry_signal.quantity,
                        entry_timestamp_utc=candle.open_utc,
                        stop_loss=entry_signal.stop_loss,
                        take_profit=entry_signal.take_profit,
                    )
            # --- exit evaluation, entry candle included ---
            if position is not None:
                stale = [s for s in signals if s.timestamp_utc <= candle.open_utc]
                if stale:
                    rejected.extend(stale)
                    signals = [s for s in signals if s.timestamp_utc > candle.open_utc]
                exit_trade = self._exit_trade(position, candle)
                if exit_trade is not None:
                    trades.append(exit_trade)
                    position = None

        unfilled = list(signals)
        open_position: OpenPosition | None = None
        if position is not None:
            last = self._candles[-1]
            mark_price = last.close
            if position.side == TradeSide.LONG:
                unrealized_pnl = (mark_price - position.entry_price) * position.quantity
            else:
                unrealized_pnl = (position.entry_price - mark_price) * position.quantity
            open_position = OpenPosition(
                position=Position(
                    symbol=position.symbol,
                    side=position.side,
                    entry_price=position.entry_price,
                    quantity=position.quantity,
                    entry_timestamp_utc=position.entry_timestamp_utc,
                ),
                mark_price=mark_price,
                mark_timestamp_utc=last.close_utc,
                unrealized_pnl=unrealized_pnl,
            )

        return BacktestResult(
            symbol=self._symbol,
            candles_processed=len(self._candles),
            trades=tuple(trades),
            open_position=open_position,
            rejected_signals=tuple(rejected),
            unfilled_signals=tuple(unfilled),
            total_realized_pnl=sum((trade.gross_pnl for trade in trades), 0.0),
        )

    @staticmethod
    def _exit_trade(position: _ActivePosition, candle: OHLCVRow) -> ExecutedTrade | None:
        """Evaluate SL/TP for one candle. Returns None if no exit occurs.

        Stop loss takes precedence when both levels are touched in the same
        candle. Adverse gaps through the stop fill at the candle open;
        otherwise an intrabar stop fills at the stop price. Take profit
        fills at the target price conservatively.
        """
        open_price = candle.open
        high = candle.high
        low = candle.low

        if position.side == TradeSide.LONG:
            stop_touched = low <= position.stop_loss
            target_touched = high >= position.take_profit
            if not stop_touched and not target_touched:
                return None
            if stop_touched:  # stop loss wins when both levels are touched
                # Adverse gap down through the stop: fill at the open,
                # which is the worse price. Ordinary intrabar stop: fill at
                # the stop price.
                exit_price = (
                    open_price if open_price < position.stop_loss else position.stop_loss
                )
                reason = ExitReason.STOP_LOSS
            else:
                exit_price = position.take_profit
                reason = ExitReason.TAKE_PROFIT
        else:
            stop_touched = high >= position.stop_loss
            target_touched = low <= position.take_profit
            if not stop_touched and not target_touched:
                return None
            if stop_touched:
                # Adverse gap up through the stop: fill at the open, which
                # is the worse price for a short. Otherwise fill at stop.
                exit_price = (
                    open_price if open_price > position.stop_loss else position.stop_loss
                )
                reason = ExitReason.STOP_LOSS
            else:
                exit_price = position.take_profit
                reason = ExitReason.TAKE_PROFIT

        if position.side == TradeSide.LONG:
            gross_pnl = (exit_price - position.entry_price) * position.quantity
        else:
            gross_pnl = (position.entry_price - exit_price) * position.quantity

        return ExecutedTrade(
            symbol=position.symbol,
            side=position.side,
            entry_price=position.entry_price,
            exit_price=exit_price,
            quantity=position.quantity,
            entry_timestamp_utc=position.entry_timestamp_utc,
            exit_timestamp_utc=candle.open_utc,
            exit_reason=reason,
            gross_pnl=gross_pnl,
        )


__all__: list[str] = ["BacktestEngine", "BacktestError"]
