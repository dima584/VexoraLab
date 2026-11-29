"""Strategy interface and example strategies for the research pipeline.

Phase 1.0 — Task 1.4: Historical Research Pipeline.

A strategy receives historical OHLCV data and produces TradeSignal objects.
Signals are generated only after a candle closes, use the candle close
timestamp, never access future candles, and respect warm-up periods.

This module defines a minimal :class:`Strategy` protocol and one example
implementation: :class:`SMACrossoverStrategy` (a demonstration strategy, not
an optimized or profitable trading system).
"""

from __future__ import annotations

import datetime
from statistics import fmean
from typing import Protocol, Sequence, runtime_checkable

from vexora.data.contracts import OHLCVRow
from vexora.quant.backtest.models import TradeSignal, TradeSide

_UTC = datetime.timezone.utc


@runtime_checkable
class Strategy(Protocol):
    """Protocol for signal-generating strategies.

    A strategy is a pure function of historical OHLCV data: given a
    chronological list of closed candles, it returns the list of
    :class:`TradeSignal` objects it would have emitted.
    """

    name: str
    parameters: dict[str, object]

    def generate_signals(self, candles: Sequence[OHLCVRow]) -> list[TradeSignal]:
        """Generate signals from historical candles.

        Parameters
        ----------
        candles : Sequence[OHLCVRow]
            Chronological, closed candles (UTC-aware timestamps).

        Returns
        -------
        list[TradeSignal]
            Signals with timestamps equal to the emitting candle's close.
            Signals are ordered chronologically.
        """
        ...


class SMACrossoverStrategy:
    """SMA Crossover strategy (demonstration only).

    Rules
    -----
    * LONG when the fast SMA crosses above the slow SMA.
    * SHORT when the fast SMA crosses below the slow SMA.
    * Signal timestamp = the close timestamp of the crossover candle.
    * Stop-loss / take-profit are percentages of the crossover candle's close.
    * No signals during the warm-up (first ``slow`` candles).
    * No repeated identical signals while the trend remains unchanged.
    * Indicators never access future candles.
    """

    def __init__(
        self,
        *,
        symbol: str,
        fast_window: int,
        slow_window: int,
        quantity: float,
        stop_loss_pct: float,
        take_profit_pct: float,
    ) -> None:
        if not isinstance(fast_window, int) or isinstance(fast_window, bool):
            raise ValueError("fast_window must be a positive integer")
        if not isinstance(slow_window, int) or isinstance(slow_window, bool):
            raise ValueError("slow_window must be a positive integer")
        if fast_window <= 0 or slow_window <= 0:
            raise ValueError("fast_window and slow_window must be positive")
        if fast_window >= slow_window:
            raise ValueError("fast_window must be smaller than slow_window")
        if isinstance(quantity, bool) or not isinstance(quantity, (int, float)):
            raise ValueError("quantity must be a real number")
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        for field_name, value in (
            ("stop_loss_pct", stop_loss_pct),
            ("take_profit_pct", take_profit_pct),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{field_name} must be a real number")
            if value <= 0:
                raise ValueError(f"{field_name} must be positive")

        self._symbol = symbol
        self._fast_window = fast_window
        self._slow_window = slow_window
        self._quantity = float(quantity)
        self._stop_loss_pct = float(stop_loss_pct)
        self._take_profit_pct = float(take_profit_pct)

    @property
    def name(self) -> str:
        return "SMA Crossover"

    @property
    def parameters(self) -> dict[str, object]:
        return {
            "symbol": self._symbol,
            "fast_window": self._fast_window,
            "slow_window": self._slow_window,
            "quantity": self._quantity,
            "stop_loss_pct": self._stop_loss_pct,
            "take_profit_pct": self._take_profit_pct,
        }

    def generate_signals(self, candles: Sequence[OHLCVRow]) -> list[TradeSignal]:
        """Generate SMA crossover signals from closed candles."""
        if len(candles) < self._slow_window:
            return []

        closes = [c.close for c in candles]
        signals: list[TradeSignal] = []
        prev_relation: str | None = None  # "above", "below", or None

        # Warm-up: both SMAs are only available from index slow_window - 1.
        for i in range(self._slow_window - 1, len(candles)):
            fast_sma = fmean(closes[i - self._fast_window + 1 : i + 1])
            slow_sma = fmean(closes[i - self._slow_window + 1 : i + 1])

            if fast_sma > slow_sma:
                relation = "above"
            elif fast_sma < slow_sma:
                relation = "below"
            else:
                relation = "neutral"

            side: TradeSide | None = None
            if (
                prev_relation is not None
                and prev_relation != relation
                and relation != "neutral"
            ):
                if relation == "above" and prev_relation == "below":
                    side = TradeSide.LONG
                elif relation == "below" and prev_relation == "above":
                    side = TradeSide.SHORT

            if side is not None:
                close_price = candles[i].close
                if side == TradeSide.LONG:
                    stop_loss = close_price * (1.0 - self._stop_loss_pct)
                    take_profit = close_price * (1.0 + self._take_profit_pct)
                else:
                    stop_loss = close_price * (1.0 + self._stop_loss_pct)
                    take_profit = close_price * (1.0 - self._take_profit_pct)

                signals.append(
                    TradeSignal(
                        symbol=self._symbol,
                        timestamp_utc=candles[i].close_utc,
                        side=side,
                        stop_loss=stop_loss,
                        take_profit=take_profit,
                        quantity=self._quantity,
                    )
                )

            prev_relation = relation

        return signals


__all__: list[str] = ["Strategy", "SMACrossoverStrategy"]
