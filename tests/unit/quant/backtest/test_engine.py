"""Unit tests for vexora.quant.backtest.engine — deterministic execution core.

All tests use synthetic OHLCV data. No exchange API calls.
"""

from __future__ import annotations

import datetime
import unittest

from vexora.data.contracts import ohlcv_row_from_dict
from vexora.quant.backtest import (
    BacktestEngine,
    DataIntegrityError,
    SignalError,
    ZERO_COST_CONFIG,
)
from vexora.quant.backtest.models import ExitReason, RejectedSignal, TradeSignal, TradeSide

_UTC = datetime.timezone.utc
_START = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
_SYMBOL = "BTC/USDT:USDT"
_TF = 60


def _candle(
    index: int,
    open_: float,
    high: float,
    low: float,
    close: float,
    tf_minutes: int = _TF,
) -> object:
    """Build one synthetic OHLCVRow on the hourly grid from _START."""
    open_utc = _START + datetime.timedelta(minutes=tf_minutes * index)
    return ohlcv_row_from_dict(
        {
            "symbol": _SYMBOL,
            "open_utc": open_utc,
            "close_utc": open_utc + datetime.timedelta(minutes=tf_minutes),
            "tf_minutes": tf_minutes,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": 1.0,
            "quote_volume": 1000.0,
            "trade_count": 10,
        }
    )


def _signal(
    offset_minutes: int = 0,
    side: TradeSide = TradeSide.LONG,
    stop_loss: float = 90.0,
    take_profit: float = 120.0,
    quantity: float = 1.0,
) -> TradeSignal:
    return TradeSignal(
        symbol=_SYMBOL,
        timestamp_utc=_START + datetime.timedelta(minutes=offset_minutes),
        side=side,
        stop_loss=stop_loss,
        take_profit=take_profit,
        quantity=quantity,
    )


class TestLongTakeProfit(unittest.TestCase):
    def test_long_tp(self) -> None:
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 120.0)
        self.assertEqual(trade.exit_reason, ExitReason.TAKE_PROFIT)
        self.assertEqual(trade.gross_pnl, 20.0)
        self.assertEqual(trade.entry_timestamp_utc, _START)
        self.assertEqual(
            trade.exit_timestamp_utc, _START + datetime.timedelta(hours=1)
        )
        self.assertIsNone(result.open_position)
        self.assertEqual(result.total_realized_pnl, 20.0)


class TestLongStopLoss(unittest.TestCase):
    def test_long_sl(self) -> None:
        candles = [
            _candle(0, 100.0, 105.0, 99.0, 104.0),
            _candle(1, 104.0, 110.0, 90.0, 102.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 95.0, 130.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 95.0)
        self.assertEqual(trade.exit_reason, ExitReason.STOP_LOSS)
        self.assertEqual(trade.gross_pnl, -5.0)
        self.assertEqual(trade.entry_timestamp_utc, _START)
        self.assertEqual(trade.exit_timestamp_utc, _START + datetime.timedelta(hours=1))
        self.assertEqual(result.total_realized_pnl, -5.0)


class TestShortTakeProfit(unittest.TestCase):
    def test_short_tp(self) -> None:
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 100.0),
            _candle(1, 100.0, 108.0, 88.0, 95.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.SHORT, 110.0, 90.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 90.0)
        self.assertEqual(trade.exit_reason, ExitReason.TAKE_PROFIT)
        self.assertEqual(trade.gross_pnl, 10.0)


class TestShortStopLoss(unittest.TestCase):
    def test_short_sl(self) -> None:
        candles = [
            _candle(0, 100.0, 104.0, 96.0, 100.0),
            _candle(1, 100.0, 108.0, 94.0, 99.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.SHORT, 105.0, 95.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 105.0)
        self.assertEqual(trade.exit_reason, ExitReason.STOP_LOSS)
        self.assertEqual(trade.gross_pnl, -5.0)


class TestBothLevelsSameCandle(unittest.TestCase):
    def test_sl_wins_when_both_touched(self) -> None:
        candles = [_candle(0, 100.0, 125.0, 90.0, 110.0)]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 95.0, 115.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        trade = result.trades[0]
        self.assertEqual(trade.exit_price, 95.0)
        self.assertEqual(trade.exit_reason, ExitReason.STOP_LOSS)
        self.assertEqual(trade.gross_pnl, -5.0)
        self.assertIsNone(result.open_position)


class TestAdverseGapThroughStop(unittest.TestCase):
    def test_long_gap_down_fills_at_open(self) -> None:
        candles = [
            _candle(0, 100.0, 105.0, 98.0, 104.0),
            _candle(1, 90.0, 94.0, 85.0, 88.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 95.0, 130.0))
        result = engine.run()

        trade = result.trades[0]
        # Open gaps down through the stop: fill at candle open (worse price).
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 90.0)
        self.assertEqual(trade.exit_reason, ExitReason.STOP_LOSS)
        self.assertEqual(trade.gross_pnl, -10.0)

    def test_short_gap_up_fills_at_open(self) -> None:
        candles = [
            _candle(0, 100.0, 102.0, 98.0, 100.0),
            _candle(1, 108.0, 112.0, 104.0, 110.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.SHORT, 105.0, 90.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 108.0)
        self.assertEqual(trade.exit_reason, ExitReason.STOP_LOSS)
        self.assertEqual(trade.gross_pnl, -8.0)


class TestTakeProfitFillsAtTargetConservatively(unittest.TestCase):
    def test_long_tp_not_filled_at_gapped_open(self) -> None:
        candles = [
            _candle(0, 100.0, 105.0, 98.0, 104.0),
            _candle(1, 115.0, 120.0, 112.0, 118.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 110.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.exit_price, 110.0)  # target, not the gapped 115 open
        self.assertEqual(trade.gross_pnl, 10.0)

    def test_short_tp_not_filled_at_gapped_open(self) -> None:
        candles = [
            _candle(0, 100.0, 102.0, 98.0, 100.0),
            _candle(1, 85.0, 88.0, 80.0, 87.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.SHORT, 110.0, 90.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.exit_price, 90.0)  # target, not the gapped 85 open
        self.assertEqual(trade.gross_pnl, 10.0)


class TestEntryCandleExits(unittest.TestCase):
    def test_entry_candle_stop_loss(self) -> None:
        candles = [_candle(0, 100.0, 105.0, 90.0, 104.0)]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 95.0, 130.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 95.0)
        self.assertEqual(trade.exit_reason, ExitReason.STOP_LOSS)
        self.assertEqual(trade.gross_pnl, -5.0)
        self.assertEqual(trade.entry_timestamp_utc, trade.exit_timestamp_utc)

    def test_entry_candle_take_profit(self) -> None:
        candles = [_candle(0, 100.0, 115.0, 98.0, 104.0)]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 110.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.exit_price, 110.0)
        self.assertEqual(trade.exit_reason, ExitReason.TAKE_PROFIT)
        self.assertEqual(trade.gross_pnl, 10.0)
        self.assertEqual(trade.entry_timestamp_utc, trade.exit_timestamp_utc)

    def test_entry_candle_adverse_gap_flat(self) -> None:
        # Open itself breaches the stop: entry and exit at the open price.
        candles = [_candle(0, 90.0, 95.0, 85.0, 89.0)]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 95.0, 130.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 90.0)
        self.assertEqual(trade.exit_price, 90.0)
        self.assertEqual(trade.gross_pnl, 0.0)
        self.assertEqual(trade.exit_reason, ExitReason.STOP_LOSS)


class TestNextCandleEntryNoLookAhead(unittest.TestCase):
    def test_signal_inside_candle_executes_on_next_open(self) -> None:
        # Signal at 00:30 must not execute inside candle [00:00, 01:00).
        candles = [
            _candle(0, 100.0, 115.0, 95.0, 110.0),
            _candle(1, 110.0, 125.0, 108.0, 120.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=_START + datetime.timedelta(minutes=30),
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=120.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        trade = result.trades[0]
        # Entry at the next candle open (01:00), never at the 100.0 open of C0.
        self.assertEqual(trade.entry_price, 110.0)
        self.assertEqual(trade.entry_timestamp_utc, _START + datetime.timedelta(hours=1))
        self.assertEqual(trade.exit_price, 120.0)
        self.assertEqual(trade.exit_reason, ExitReason.TAKE_PROFIT)

    def test_signal_at_candle_close_executes_on_next_open(self) -> None:
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 205.0, 104.0, 110.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        # Signal exactly at C0 close (01:00) enters C1 at its open.
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].close_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        self.assertEqual(result.trades[0].entry_price, 108.0)
        self.assertEqual(result.trades[0].entry_timestamp_utc, candles[1].open_utc)
        self.assertEqual(result.trades[0].exit_price, 200.0)


class TestSequentialTrades(unittest.TestCase):
    def test_sequential_long_trades(self) -> None:
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 120.0, 105.0, 118.0),
            _candle(2, 118.0, 122.0, 110.0, 120.0),
            _candle(3, 120.0, 125.0, 118.0, 122.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0))
        # Second signal arrives while the first position is open; it must be
        # filled only after the first trade closes.
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=_START + datetime.timedelta(minutes=90),
                side=TradeSide.LONG,
                stop_loss=112.0,
                take_profit=130.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 2)
        t1, t2 = result.trades
        self.assertEqual(t1.exit_price, 120.0)
        self.assertEqual(t1.gross_pnl, 20.0)
        self.assertEqual(t1.exit_timestamp_utc, candles[1].open_utc)
        self.assertEqual(t2.entry_price, 118.0)
        self.assertEqual(t2.entry_timestamp_utc, candles[2].open_utc)
        self.assertEqual(t2.exit_price, 112.0)
        self.assertEqual(t2.exit_reason, ExitReason.STOP_LOSS)
        self.assertEqual(t2.gross_pnl, -6.0)
        self.assertEqual(result.total_realized_pnl, 14.0)
        self.assertIsNone(result.open_position)


class TestOverlappingSignalRejected(unittest.TestCase):
    def test_signal_while_position_open_is_rejected(self) -> None:
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 115.0, 105.0, 112.0),
            _candle(2, 112.0, 118.0, 110.0, 115.0),
        ]
        first = _signal(0, TradeSide.LONG, 90.0, 200.0)
        second = _signal(30, TradeSide.LONG, 90.0, 200.0)
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(first)
        engine.submit_signal(second)
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertEqual(len(result.rejected_signals), 1)
        rejected = result.rejected_signals[0]
        self.assertIsInstance(rejected, RejectedSignal)
        self.assertEqual(rejected.signal, second)
        self.assertIn("overlap", rejected.reason)
        self.assertIsNotNone(result.open_position)
        self.assertEqual(result.open_position.position.entry_price, 100.0)


class TestEndOfDataOpenPosition(unittest.TestCase):
    def test_open_position_reported_unrealized_not_closed(self) -> None:
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 115.0, 105.0, 112.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertEqual(result.total_realized_pnl, 0.0)
        self.assertIsNotNone(result.open_position)
        open_position = result.open_position
        self.assertEqual(open_position.position.entry_price, 100.0)
        self.assertEqual(open_position.position.quantity, 1.0)
        self.assertEqual(open_position.position.entry_timestamp_utc, _START)
        # Marked to the last available close, never silently closed.
        self.assertEqual(open_position.mark_price, 112.0)
        self.assertEqual(open_position.mark_timestamp_utc, candles[1].close_utc)
        self.assertEqual(open_position.unrealized_pnl, 12.0)
        self.assertEqual(open_position.position.entry_timestamp_utc.tzinfo, _UTC)


class TestSignalAfterEndOfData(unittest.TestCase):
    def test_unfilled_signal_reported(self) -> None:
        candles = [_candle(0, 100.0, 110.0, 95.0, 108.0)]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        late_signal = _signal(120, TradeSide.LONG, 90.0, 120.0)
        engine.submit_signal(late_signal)
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertEqual(result.unfilled_signals, (late_signal,))
        self.assertIsNone(result.open_position)


class TestUTCTimestampPreservation(unittest.TestCase):
    def test_entry_and_exit_timestamps_are_utc_candle_opens(self) -> None:
        start = datetime.datetime(2024, 1, 15, 3, 0, 0, tzinfo=_UTC)
        candles = [
            ohlcv_row_from_dict(
                {
                    "symbol": _SYMBOL,
                    "open_utc": start,
                    "close_utc": start + datetime.timedelta(hours=1),
                    "tf_minutes": 60,
                    "open": 100.0,
                    "high": 110.0,
                    "low": 95.0,
                    "close": 105.0,
                    "volume": 1.0,
                    "quote_volume": 1000.0,
                    "trade_count": 10,
                }
            ),
            ohlcv_row_from_dict(
                {
                    "symbol": _SYMBOL,
                    "open_utc": start + datetime.timedelta(hours=1),
                    "close_utc": start + datetime.timedelta(hours=2),
                    "tf_minutes": 60,
                    "open": 105.0,
                    "high": 125.0,
                    "low": 100.0,
                    "close": 120.0,
                    "volume": 1.0,
                    "quote_volume": 1000.0,
                    "trade_count": 10,
                }
            ),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.entry_timestamp_utc, candles[0].open_utc)
        self.assertEqual(trade.exit_timestamp_utc, candles[1].open_utc)
        self.assertIsNotNone(trade.entry_timestamp_utc.tzinfo)
        self.assertEqual(trade.entry_timestamp_utc.tzinfo, _UTC)
        self.assertEqual(trade.exit_timestamp_utc.tzinfo, _UTC)


class TestInputDataIntegrity(unittest.TestCase):
    def test_empty_candles_rejected(self) -> None:
        with self.assertRaises(DataIntegrityError):
            BacktestEngine(_SYMBOL, [])

    def test_unsorted_candles_rejected(self) -> None:
        candles = [_candle(1, 101.0, 111.0, 96.0, 109.0), _candle(0, 100.0, 110.0, 95.0, 108.0)]
        with self.assertRaises(DataIntegrityError):
            BacktestEngine(_SYMBOL, candles)

    def test_duplicate_candle_rejected(self) -> None:
        row = _candle(0, 100.0, 110.0, 95.0, 108.0)
        with self.assertRaises(DataIntegrityError):
            BacktestEngine(_SYMBOL, [row, row])

    def test_wrong_symbol_rejected(self) -> None:
        with self.assertRaises(DataIntegrityError):
            BacktestEngine("1000PEPE/USDT:USDT", [_candle(0, 100.0, 110.0, 95.0, 108.0)])

    def test_signal_wrong_symbol_rejected(self) -> None:
        engine = BacktestEngine(_SYMBOL, [_candle(0, 100.0, 110.0, 95.0, 108.0)], cost_config=ZERO_COST_CONFIG)
        bad = TradeSignal(
            symbol="1000PEPE/USDT:USDT",
            timestamp_utc=_START,
            side=TradeSide.LONG,
            stop_loss=1.0,
            take_profit=2.0,
            quantity=1.0,
        )
        with self.assertRaises(SignalError):
            engine.submit_signal(bad)

    def test_input_rows_not_modified(self) -> None:
        row = _candle(0, 100.0, 110.0, 95.0, 108.0)
        before = (row.open, row.high, row.low, row.close, row.open_utc, row.close_utc)
        engine = BacktestEngine(_SYMBOL, [row], cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0))
        engine.run()
        after = (row.open, row.high, row.low, row.close, row.open_utc, row.close_utc)
        self.assertEqual(before, after)


class TestInvalidSignals(unittest.TestCase):
    def test_invalid_prices_and_quantity(self) -> None:
        base = dict(
            symbol=_SYMBOL,
            timestamp_utc=_START,
            side=TradeSide.LONG,
            stop_loss=90.0,
            take_profit=120.0,
            quantity=1.0,
        )
        with self.assertRaises(ValueError):
            TradeSignal(**{**base, "timestamp_utc": datetime.datetime(2024, 1, 15, 1, 0, 0)})
        with self.assertRaises(ValueError):
            TradeSignal(**{**base, "stop_loss": -1.0})
        with self.assertRaises(ValueError):
            TradeSignal(**{**base, "take_profit": float("nan")})
        with self.assertRaises(ValueError):
            TradeSignal(**{**base, "quantity": 0.0})

    def test_long_ordering_and_short_ordering(self) -> None:
        long_base = dict(
            symbol=_SYMBOL,
            timestamp_utc=_START,
            side=TradeSide.LONG,
            stop_loss=120.0,
            take_profit=100.0,
            quantity=1.0,
        )
        with self.assertRaises(ValueError):
            TradeSignal(**long_base)
        short_base = dict(
            symbol=_SYMBOL,
            timestamp_utc=_START,
            side=TradeSide.SHORT,
            stop_loss=90.0,
            take_profit=110.0,
            quantity=1.0,
        )
        with self.assertRaises(ValueError):
            TradeSignal(**short_base)


if __name__ == "__main__":
    unittest.main()
