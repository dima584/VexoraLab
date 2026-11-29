"""Unit tests for vexora.quant.backtest.research.strategy (Task 1.4).

Synthetic candles only; no exchange API calls.
"""

from __future__ import annotations

import datetime
import unittest

from vexora.data.contracts import ohlcv_row_from_dict
from vexora.quant.backtest.models import TradeSide
from vexora.quant.backtest.research.strategy import SMACrossoverStrategy

_UTC = datetime.timezone.utc
_START = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
_SYMBOL = "BTC/USDT:USDT"


def _candle(index: int, close: float, tf_minutes: int = 60):
    open_utc = _START + datetime.timedelta(minutes=tf_minutes * index)
    return ohlcv_row_from_dict(
        {
            "symbol": _SYMBOL,
            "open_utc": open_utc,
            "close_utc": open_utc + datetime.timedelta(minutes=tf_minutes),
            "tf_minutes": tf_minutes,
            "open": close,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": 1.0,
            "quote_volume": 1000.0,
            "trade_count": 10,
        }
    )


def _strategy(fast: int = 2, slow: int = 3, quantity: float = 1.0, slp: float = 0.05, tp: float = 0.10):
    return SMACrossoverStrategy(
        symbol=_SYMBOL,
        fast_window=fast,
        slow_window=slow,
        quantity=quantity,
        stop_loss_pct=slp,
        take_profit_pct=tp,
    )


class TestSMACrossoverWarmup(unittest.TestCase):
    def test_insufficient_history_no_signals(self) -> None:
        # slow_window=3: need at least 3 candles; first available index is 2
        # but no cross can be detected without a previous relation.
        candles = [_candle(0, 100.0), _candle(1, 100.0)]
        signals = _strategy().generate_signals(candles)
        self.assertEqual(signals, [])

    def test_first_available_candle_no_signal(self) -> None:
        # At the first candle where both SMAs exist, prev_relation is None,
        # so no cross can be confirmed.
        candles = [_candle(0, 100.0), _candle(1, 100.0), _candle(2, 100.0)]
        signals = _strategy().generate_signals(candles)
        self.assertEqual(signals, [])


class TestSMACrossoverLong(unittest.TestCase):
    def test_long_crossover_signal(self) -> None:
        # closes: 100 100 100 90 90 110 -> at i=5 fast crosses above slow.
        candles = [
            _candle(0, 100.0),
            _candle(1, 100.0),
            _candle(2, 100.0),
            _candle(3, 90.0),
            _candle(4, 90.0),
            _candle(5, 110.0),
        ]
        signals = _strategy().generate_signals(candles)

        self.assertEqual(len(signals), 1)
        sig = signals[0]
        self.assertEqual(sig.side, TradeSide.LONG)
        # Signal timestamp = crossover candle close.
        self.assertEqual(sig.timestamp_utc, candles[5].close_utc)
        self.assertEqual(sig.quantity, 1.0)
        close = candles[5].close
        self.assertEqual(sig.stop_loss, close * (1 - 0.05))
        self.assertEqual(sig.take_profit, close * (1 + 0.10))
        self.assertEqual(sig.timestamp_utc.tzinfo, _UTC)


class TestSMACrossoverShort(unittest.TestCase):
    def test_short_crossover_signal(self) -> None:
        # closes: 100 100 100 110 110 90 -> at i=5 fast crosses below slow.
        candles = [
            _candle(0, 100.0),
            _candle(1, 100.0),
            _candle(2, 100.0),
            _candle(3, 110.0),
            _candle(4, 110.0),
            _candle(5, 90.0),
        ]
        signals = _strategy().generate_signals(candles)

        self.assertEqual(len(signals), 1)
        sig = signals[0]
        self.assertEqual(sig.side, TradeSide.SHORT)
        self.assertEqual(sig.timestamp_utc, candles[5].close_utc)
        close = candles[5].close
        self.assertEqual(sig.stop_loss, close * (1 + 0.05))
        self.assertEqual(sig.take_profit, close * (1 - 0.10))


class TestSMACrossoverNoRepeatedSignal(unittest.TestCase):
    def test_no_repeat_while_trend_unchanged(self) -> None:
        # After the LONG cross at i=5, fast stays above slow at i=6: no new
        # identical signal.
        candles = [
            _candle(0, 100.0),
            _candle(1, 100.0),
            _candle(2, 100.0),
            _candle(3, 90.0),
            _candle(4, 90.0),
            _candle(5, 110.0),
            _candle(6, 115.0),
            _candle(7, 120.0),
        ]
        signals = _strategy().generate_signals(candles)
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0].side, TradeSide.LONG)


class TestSMACrossoverNoFutureData(unittest.TestCase):
    def test_signal_only_uses_past_and_current_closes(self) -> None:
        # Signal at i=5 must only depend on closes up to i=5; changing a
        # later candle must not alter the signal.
        base = [
            _candle(0, 100.0),
            _candle(1, 100.0),
            _candle(2, 100.0),
            _candle(3, 90.0),
            _candle(4, 90.0),
            _candle(5, 110.0),
        ]
        with_future = list(base)
        with_future.append(_candle(6, 999999.0))  # absurd future close
        sig_base = _strategy().generate_signals(base)
        sig_future = _strategy().generate_signals(with_future)
        self.assertEqual(sig_base, sig_future)


class TestSMACrossoverValidation(unittest.TestCase):
    def test_invalid_windows_rejected(self) -> None:
        with self.assertRaises(ValueError):
            SMACrossoverStrategy(symbol=_SYMBOL, fast_window=3, slow_window=2, quantity=1.0, stop_loss_pct=0.05, take_profit_pct=0.10)
        with self.assertRaises(ValueError):
            SMACrossoverStrategy(symbol=_SYMBOL, fast_window=0, slow_window=3, quantity=1.0, stop_loss_pct=0.05, take_profit_pct=0.10)
        with self.assertRaises(ValueError):
            SMACrossoverStrategy(symbol=_SYMBOL, fast_window=2, slow_window=2, quantity=1.0, stop_loss_pct=0.05, take_profit_pct=0.10)

    def test_invalid_quantity_and_pct_rejected(self) -> None:
        with self.assertRaises(ValueError):
            SMACrossoverStrategy(symbol=_SYMBOL, fast_window=2, slow_window=3, quantity=0.0, stop_loss_pct=0.05, take_profit_pct=0.10)
        with self.assertRaises(ValueError):
            SMACrossoverStrategy(symbol=_SYMBOL, fast_window=2, slow_window=3, quantity=1.0, stop_loss_pct=0.0, take_profit_pct=0.10)
        with self.assertRaises(ValueError):
            SMACrossoverStrategy(symbol=_SYMBOL, fast_window=2, slow_window=3, quantity=1.0, stop_loss_pct=0.05, take_profit_pct=-0.10)

    def test_parameters_and_name(self) -> None:
        s = _strategy(fast=5, slow=20, quantity=2.5, slp=0.02, tp=0.04)
        self.assertEqual(s.name, "SMA Crossover")
        params = s.parameters
        self.assertEqual(params["fast_window"], 5)
        self.assertEqual(params["slow_window"], 20)
        self.assertEqual(params["quantity"], 2.5)
        self.assertEqual(params["stop_loss_pct"], 0.02)
        self.assertEqual(params["take_profit_pct"], 0.04)
        self.assertEqual(params["symbol"], _SYMBOL)


if __name__ == "__main__":
    unittest.main()
