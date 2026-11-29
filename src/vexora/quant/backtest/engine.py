"""Deterministic, event-driven historical execution core.

Phase 1.0 — Tasks 1.1 & 1.2: Execution Core + Trading Costs / Portfolio
Accounting.

The engine replays a chronological OHLCV series candle by candle and
executes trade signals without look-ahead:

* A signal is filled at the open of the first candle whose open is at or
  after the signal timestamp — never inside the preceding candle, never
  inside the signal candle itself.
* Entry price equals the entry candle's open before slippage. Slippage is
  applied adversely per execution direction; taker fees are charged per
  executed side (entry and exit).
* One active position per symbol; signals arriving while a position is open
  are rejected with an explicit reason (no overlapping positions).
* Initial margin is reserved on entry (not deducted from balance) and
  released on exit. A new position is rejected if required margin exceeds
  available margin or the configured maximum margin utilization.
* SL/TP are evaluated on every candle while a position is open, including
  the entry candle. When both levels are touched in the same candle, the
  stop loss wins.
* Adverse gaps through a stop fill at the candle open (worse price);
  ordinary intrabar stops fill at the stop price; take profits fill at the
  target price conservatively.
* An open position at the end of the data is reported explicitly as an
  unrealized open position — it is never silently closed.
* An immutable equity snapshot is recorded initially and after each
  processed candle.

Input OHLCV rows are never modified. Candles are processed strictly
chronologically; duplicates and out-of-order candles are rejected.
"""

from __future__ import annotations

import datetime
from typing import Sequence

from vexora.data.contracts import OHLCVRow

from .costs import (
    DEFAULT_PORTFOLIO_CONFIG,
    ZERO_COST_CONFIG,
    PortfolioConfig,
    TradingCostConfig,
)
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

_UTC = datetime.timezone.utc


class _ActivePosition:
    """Mutable internal state of the single active position."""

    __slots__ = (
        "symbol",
        "side",
        "entry_price",
        "reference_entry_price",
        "quantity",
        "entry_timestamp_utc",
        "stop_loss",
        "take_profit",
        "entry_fee",
        "accumulated_funding_pnl",
        "funding_payments_count",
    )

    def __init__(
        self,
        *,
        symbol: str,
        side: TradeSide,
        entry_price: float,
        reference_entry_price: float,
        quantity: float,
        entry_timestamp_utc: datetime.datetime,
        stop_loss: float,
        take_profit: float,
        entry_fee: float,
    ) -> None:
        self.symbol = symbol
        self.side = side
        self.entry_price = entry_price
        self.reference_entry_price = reference_entry_price
        self.quantity = quantity
        self.entry_timestamp_utc = entry_timestamp_utc
        self.stop_loss = stop_loss
        self.take_profit = take_profit
        self.entry_fee = entry_fee
        self.accumulated_funding_pnl = 0.0
        self.funding_payments_count = 0


class BacktestEngine:
    """Event-driven execution engine over one chronological OHLCV series.

    Optionally accepts funding rate events that are settled against any open
    position at or before each candle's open timestamp. Funding settlement
    uses the mark price and funding rate from each event; it is applied to
    the wallet balance and tracked separately from trading fees.

    Timing policy:
        Funding events are matched to candle boundaries at second precision.
        Binance fundingTime may carry millisecond precision, but OHLCV data
        only supports second-precision boundaries. Timestamps are compared at
        second precision (microseconds truncated). The exact timestamp is
        preserved in all records; the matching policy is explicitly documented
        and reported in analytics output.
    """

    timing_policy = (
        "Funding events are matched to candle boundaries at second precision "
        "(microseconds truncated for matching). Exact Binance funding_time_utc "
        "is preserved in all records. Event ordering at a boundary: (1) settle "
        "funding for positions open before the timestamp, (2) process new "
        "entries at the timestamp, (3) continue candle execution."
    )

    def __init__(
        self,
        symbol: str,
        candles: Sequence[OHLCVRow],
        *,
        cost_config: TradingCostConfig | None = None,
        portfolio_config: PortfolioConfig | None = None,
        funding_events: Sequence[dict] | None = None,
    ) -> None:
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
        self._cost_config = cost_config or ZERO_COST_CONFIG
        self._portfolio_config = portfolio_config or DEFAULT_PORTFOLIO_CONFIG
        self._signals: list[TradeSignal] = []

        # Funding events: sorted list of dicts with keys
        # funding_time_utc, funding_rate, mark_price. Must be chronological.
        # Exact Binance funding_time_utc is preserved (including millisecond
        # precision). For alignment with candle boundaries (which are at
        # second precision), timestamps are compared at second precision.
        # This timing policy is explicitly documented in report metadata.
        self._funding_events: tuple[dict, ...] = tuple(
            sorted(
                funding_events or [],
                key=lambda e: e["funding_time_utc"],
            )
        )
        # Validate funding event timestamps are UTC-aware.
        for ev in self._funding_events:
            if ev["funding_time_utc"].tzinfo is None:
                raise DataIntegrityError(
                    f"funding event timestamp {ev['funding_time_utc']!r} is not "
                    "UTC-aware"
                )
        # Validate each funding event aligns with an exact candle open
        # boundary at second precision. Binance fundingTime may carry
        # millisecond precision, but OHLCV data only supports second-precision
        # boundaries. The timing policy (second-precision matching) is
        # documented in the report metadata.
        candle_open_times = {
            c.open_utc.replace(microsecond=0) for c in self._candles
        }
        for ev in self._funding_events:
            ev_ts = ev["funding_time_utc"].replace(microsecond=0)
            if ev_ts not in candle_open_times:
                raise DataIntegrityError(
                    f"funding event at {ev['funding_time_utc']!r} does not align "
                    "with any candle open/close boundary at second precision; "
                    "exact intrabar ordering cannot be established from OHLCV "
                    "data alone"
                )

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

    # ------------------------------------------------------------------
    # Cost helpers
    # ------------------------------------------------------------------
    def _slip_price(self, reference_price: float, side: TradeSide, is_exit: bool) -> float:
        """Apply adverse slippage to a reference price.

        Buy fills are marked up, sell fills are marked down:
            LONG entry (buy)  -> reference * (1 + slippage)
            LONG exit   (sell)-> reference * (1 - slippage)
            SHORT entry (sell)-> reference * (1 - slippage)
            SHORT exit  (buy) -> reference * (1 + slippage)
        """
        rate = self._cost_config.slippage_rate
        if side == TradeSide.LONG:
            multiplier = 1.0 - rate if is_exit else 1.0 + rate
        else:
            multiplier = 1.0 + rate if is_exit else 1.0 - rate
        return reference_price * multiplier

    def _fee(self, price: float, quantity: float) -> float:
        return abs(price * quantity) * self._cost_config.taker_fee_rate

    # ------------------------------------------------------------------
    # Funding settlement
    # ------------------------------------------------------------------
    def _settle_funding_at(
        self,
        timestamp_utc: datetime.datetime,
    ) -> None:
        """Settle funding events whose timestamp equals ``timestamp_utc``.

        Timing policy (documented in report metadata):
        Funding events are settled at candle boundaries at second precision.
        Binance fundingTime may carry millisecond precision (e.g. .001s), but
        OHLCV data only supports second-precision boundaries. Events are
        matched to candle boundaries by comparing timestamps at second
        precision (microseconds truncated). This is NOT silent truncation --
        the exact timestamp is preserved in all records, and the matching
        policy is explicitly documented.

        Event ordering at a funding boundary:
        1. Settle funding for positions open immediately before this timestamp.
        2. Process new entries at this timestamp.
        3. Continue candle execution.

        A position opened exactly at the boundary does NOT receive or pay
        the funding event at that boundary (settlement happens before entry
        evaluation). A position closed before an event does not receive or
        pay that event.

        Parameters
        ----------
        timestamp_utc : datetime.datetime
            Candle boundary timestamp (second precision).
        """
        target_ts = timestamp_utc.replace(microsecond=0)
        while self._funding_idx < len(self._funding_events):
            ev = self._funding_events[self._funding_idx]
            ev_ts = ev["funding_time_utc"].replace(microsecond=0)
            if ev_ts != target_ts:
                if ev_ts > target_ts:
                    break
                self._funding_idx += 1
                continue
            self._funding_idx += 1

            if self._position is None:
                continue  # No position to settle funding against.

            rate = ev["funding_rate"]
            mark_price = ev["mark_price"]
            notional = abs(self._position.quantity) * mark_price

            position_direction = 1.0 if self._position.side == TradeSide.LONG else -1.0
            funding_pnl = -position_direction * notional * rate

            self._balance += funding_pnl
            self._total_funding_pnl += funding_pnl
            self._funding_payments_count += 1

            self._position.accumulated_funding_pnl += funding_pnl
            self._position.funding_payments_count += 1

    def _unrealized_pnl(
        self, position: _ActivePosition, mark_price: float
    ) -> float:
        if position.side == TradeSide.LONG:
            return (mark_price - position.entry_price) * position.quantity
        return (position.entry_price - mark_price) * position.quantity

    # ------------------------------------------------------------------
    # Entry
    # ------------------------------------------------------------------
    def _try_entry(
        self,
        signal: TradeSignal,
        candle: OHLCVRow,
        balance: float,
        used_margin: float,
    ) -> str | None:
        """Attempt to open a position from ``signal`` on ``candle``.

        Returns None on success (mutating the passed-in portfolio state via
        the closure-bound engine fields) or a rejection reason string.
        """
        config = self._portfolio_config
        reference_entry = candle.open
        actual_entry = self._slip_price(reference_entry, signal.side, is_exit=False)
        entry_fee = self._fee(actual_entry, signal.quantity)
        notional = actual_entry * signal.quantity
        required_margin = notional / config.leverage

        equity_now = balance  # flat when entering: no unrealized PnL
        available_margin = equity_now - used_margin  # used_margin == 0 when flat

        if required_margin > available_margin:
            return (
                f"insufficient margin: required margin {required_margin:.6f} "
                f"exceeds available margin {available_margin:.6f}"
            )
        max_allowed = config.max_margin_utilization * equity_now
        if required_margin > max_allowed:
            return (
                f"exceeds maximum margin utilization: required margin "
                f"{required_margin:.6f} > {config.max_margin_utilization:.0%} "
                f"of equity {equity_now:.6f}"
            )

        # --- execute entry ---
        self._balance -= entry_fee
        self._used_margin = required_margin
        self._total_fees += entry_fee
        self._position = _ActivePosition(
            symbol=self._symbol,
            side=signal.side,
            entry_price=actual_entry,
            reference_entry_price=reference_entry,
            quantity=signal.quantity,
            entry_timestamp_utc=candle.open_utc,
            stop_loss=signal.stop_loss,
            take_profit=signal.take_profit,
            entry_fee=entry_fee,
        )
        return None

    # ------------------------------------------------------------------
    # Exit
    # ------------------------------------------------------------------
    def _try_exit(
        self,
        position: _ActivePosition,
        candle: OHLCVRow,
    ) -> ExecutedTrade | None:
        """Evaluate SL/TP for one candle. Returns None if no exit occurs.

        On exit: release reserved margin, apply gross realized PnL, deduct
        the exit fee from the wallet balance.
        """
        open_price = candle.open
        high = candle.high
        low = candle.low

        if position.side == TradeSide.LONG:
            stop_touched = low <= position.stop_loss
            target_touched = high >= position.take_profit
        else:
            stop_touched = high >= position.stop_loss
            target_touched = low <= position.take_profit

        if not stop_touched and not target_touched:
            return None

        if stop_touched:  # stop loss wins when both levels are touched
            # Adverse gap through the stop: fill at the candle open, which
            # is the worse price. Ordinary intrabar stop: fill at the stop.
            if position.side == TradeSide.LONG:
                adverse_gap = open_price < position.stop_loss
            else:
                adverse_gap = open_price > position.stop_loss
            reference_exit = open_price if adverse_gap else position.stop_loss
            reason = ExitReason.STOP_LOSS
        else:
            reference_exit = position.take_profit  # conservative fill at target
            reason = ExitReason.TAKE_PROFIT

        actual_exit = self._slip_price(reference_exit, position.side, is_exit=True)
        exit_fee = self._fee(actual_exit, position.quantity)

        if position.side == TradeSide.LONG:
            gross_pnl = (actual_exit - position.entry_price) * position.quantity
        else:
            gross_pnl = (position.entry_price - actual_exit) * position.quantity

        # Net PnL includes accumulated funding while the position was open.
        net_pnl = gross_pnl - position.entry_fee - exit_fee + position.accumulated_funding_pnl

        # --- portfolio updates on exit ---
        self._balance += gross_pnl - exit_fee
        self._used_margin = 0.0
        self._total_fees += exit_fee
        self._realized_pnl += net_pnl

        return ExecutedTrade(
            symbol=position.symbol,
            side=position.side,
            entry_price=position.entry_price,
            exit_price=actual_exit,
            quantity=position.quantity,
            entry_timestamp_utc=position.entry_timestamp_utc,
            exit_timestamp_utc=candle.open_utc,
            exit_reason=reason,
            gross_pnl=gross_pnl,
            reference_entry_price=position.reference_entry_price,
            reference_exit_price=reference_exit,
            actual_entry_price=position.entry_price,
            actual_exit_price=actual_exit,
            entry_fee=position.entry_fee,
            exit_fee=exit_fee,
            total_fees=position.entry_fee + exit_fee,
            net_pnl=net_pnl,
            funding_pnl=position.accumulated_funding_pnl,
        )

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run(self) -> BacktestResult:
        """Run the deterministic simulation and return the result."""
        config = self._portfolio_config

        # Portfolio state (mutated during the run).
        self._balance = config.initial_balance
        self._used_margin = 0.0
        self._total_fees = 0.0
        self._total_funding_pnl = 0.0
        self._funding_payments_count = 0
        self._realized_pnl = 0.0
        self._position: _ActivePosition | None = None
        self._funding_idx = 0
        signals = sorted(self._signals, key=lambda s: s.timestamp_utc)
        trades: list[ExecutedTrade] = []
        rejected: list[RejectedSignal] = []
        equity_curve: list[EquitySnapshot] = []
        sig_idx = 0

        def equity_snapshot(
            timestamp_utc: datetime.datetime, mark_price: float
        ) -> None:
            mark_to_market_unrealized = 0.0
            if self._position is not None:
                mark_to_market_unrealized = self._unrealized_pnl(
                    self._position, mark_price
                )
            # Unrealized PnL is pure mark-to-market. Funding cashflows are
            # already reflected in wallet_balance via _settle_funding_at.
            unrealized = mark_to_market_unrealized
            equity = self._balance + unrealized
            available = equity - self._used_margin
            equity_curve.append(
                EquitySnapshot(
                    timestamp_utc=timestamp_utc,
                    wallet_balance=self._balance,
                    equity=equity,
                    realized_pnl=self._realized_pnl,
                    unrealized_pnl=unrealized,
                    used_margin=self._used_margin,
                    available_margin=available,
                    cumulative_fees=self._total_fees,
                    cumulative_funding_pnl=self._total_funding_pnl,
                )
            )

        # --- initial snapshot (flat: no unrealized PnL, no margin used) ---
        equity_snapshot(self._candles[0].open_utc, self._candles[0].open)

        for candle in self._candles:
            mark = candle.close

            # --- settle funding at this candle's open boundary ---
            self._settle_funding_at(candle.open_utc)

            # --- entry: only when flat ---
            if self._position is None:
                while (
                    sig_idx < len(signals)
                    and signals[sig_idx].timestamp_utc <= candle.open_utc
                ):
                    signal = signals[sig_idx]
                    sig_idx += 1
                    reason = self._try_entry(signal, candle, self._balance, self._used_margin)
                    if reason is None:
                        break
                    rejected.append(RejectedSignal(signal, reason))

            # --- exit evaluation, entry candle included ---
            if self._position is not None:
                while (
                    sig_idx < len(signals)
                    and signals[sig_idx].timestamp_utc <= candle.open_utc
                ):
                    signal = signals[sig_idx]
                    sig_idx += 1
                    rejected.append(
                        RejectedSignal(signal, "overlap: position already open for symbol")
                    )
                exit_trade = self._try_exit(self._position, candle)
                if exit_trade is not None:
                    trades.append(exit_trade)
                    self._position = None

            # --- equity snapshot after processing this candle ---
            equity_snapshot(candle.close_utc, candle.close)

        # --- settle any remaining funding events at the end boundary ---
        if self._candles:
            self._settle_funding_at(self._candles[-1].close_utc)

        unfilled = list(signals[sig_idx:])

        open_position: OpenPosition | None = None
        if self._position is not None:
            last = self._candles[-1]
            mark_price = last.close
            # Unrealized PnL is pure mark-to-market. Funding is already in
            # wallet_balance via _settle_funding_at.
            mark_to_market_unrealized = self._unrealized_pnl(self._position, mark_price)
            unrealized = mark_to_market_unrealized
            open_position = OpenPosition(
                position=Position(
                    symbol=self._position.symbol,
                    side=self._position.side,
                    entry_price=self._position.entry_price,
                    quantity=self._position.quantity,
                    entry_timestamp_utc=self._position.entry_timestamp_utc,
                ),
                mark_price=mark_price,
                mark_timestamp_utc=last.close_utc,
                unrealized_pnl=unrealized,
                funding_pnl=self._position.accumulated_funding_pnl,
                funding_payments_count=self._position.funding_payments_count,
            )

        final_equity = self._balance + (
            self._unrealized_pnl(self._position, self._candles[-1].close)
            if self._position is not None
            else 0.0
        )
        final_available = final_equity - self._used_margin

        # --- Accounting reconciliation fields ---
        realized_gross_pnl = sum((trade.gross_pnl for trade in trades), 0.0)
        realized_net_pnl = sum((trade.net_pnl for trade in trades), 0.0)
        if self._position is not None:
            unrealized_gross_pnl = self._unrealized_pnl(
                self._position, self._candles[-1].close
            )
        else:
            unrealized_gross_pnl = 0.0

        # total_net_pnl = final_equity - initial_balance (includes realized
        # trading PnL, open-position unrealized PnL, fees, and funding).
        total_net_pnl = final_equity - self._portfolio_config.initial_balance

        return BacktestResult(
            symbol=self._symbol,
            candles_processed=len(self._candles),
            trades=tuple(trades),
            open_position=open_position,
            rejected_signals=tuple(rejected),
            unfilled_signals=tuple(unfilled),
            total_realized_pnl=sum((trade.gross_pnl for trade in trades), 0.0),
            total_net_pnl=total_net_pnl,
            total_fees=self._total_fees,
            equity_curve=tuple(equity_curve),
            final_wallet_balance=self._balance,
            final_equity=final_equity,
            final_used_margin=self._used_margin,
            final_available_margin=final_available,
            total_funding_pnl=self._total_funding_pnl,
            funding_payments_count=self._funding_payments_count,
            realized_gross_pnl=realized_gross_pnl,
            unrealized_gross_pnl=unrealized_gross_pnl,
            realized_net_pnl=realized_net_pnl,
        )


__all__: list[str] = ["BacktestEngine", "BacktestError"]
