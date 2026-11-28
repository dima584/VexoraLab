"""Unit tests for vexora.quant.backtest models (trade models)."""

from __future__ import annotations

import datetime
import math
import unittest

from vexora.quant.backtest.models import (
    ExecutedTrade,
    ExitReason,
    OpenPosition,
    Position,
    TradeSide,
    TradeSignal,
)

_UTC = datetime.timezone.utc


class TestTradeSide(unittest.TestCase):
    def test_values(self) -> None:
        self.assertEqual(TradeSide.LONG.value, "LONG")
        self.assertEqual(TradeSide.SHORT.value, "SHORT")


class TestExitReason(unittest.TestCase):
    def test_values(self) -> None:
        self.assertEqual(ExitReason.STOP_LOSS.value, "STOP_LOSS")
        self.assertEqual(ExitReason.TAKE_PROFIT.value, "TAKE_PROFIT")


class TestTradeSignal(unittest.TestCase):
    def _base(self) -> dict:
        return {
            "symbol": "BTC/USDT:USDT",
            "timestamp_utc": datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC),
            "side": TradeSide.LONG,
            "stop_loss": 90.0,
            "take_profit": 120.0,
            "quantity": 1.0,
        }

    def test_valid_long_signal(self) -> None:
        signal = TradeSignal(**self._base())
        self.assertEqual(signal.symbol, "BTC/USDT:USDT")
        self.assertEqual(signal.side, TradeSide.LONG)
        self.assertEqual(signal.stop_loss, 90.0)
        self.assertEqual(signal.take_profit, 120.0)
        self.assertEqual(signal.quantity, 1.0)

    def test_timestamp_is_stored_as_utc(self) -> None:
        offset = datetime.timezone(datetime.timedelta(hours=2))
        local = datetime.datetime(2024, 1, 15, 3, 0, 0, tzinfo=offset)
        signal = TradeSignal(**{**self._base(), "timestamp_utc": local})
        self.assertEqual(
            signal.timestamp_utc,
            datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC),
        )
        self.assertEqual(signal.timestamp_utc.tzinfo, _UTC)

    def test_naive_timestamp_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TradeSignal(
                **{**self._base(), "timestamp_utc": datetime.datetime(2024, 1, 15, 1, 0, 0)}
            )

    def test_non_positive_price_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TradeSignal(**{**self._base(), "stop_loss": 0.0})
        with self.assertRaises(ValueError):
            TradeSignal(**{**self._base(), "take_profit": -5.0})

    def test_non_positive_quantity_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TradeSignal(**{**self._base(), "quantity": 0.0})
        with self.assertRaises(ValueError):
            TradeSignal(**{**self._base(), "quantity": float("-inf")})

    def test_nan_price_rejected(self) -> None:
        with self.assertRaises(ValueError):
            TradeSignal(**{**self._base(), "stop_loss": math.nan})

    def test_long_requires_stop_below_target(self) -> None:
        with self.assertRaises(ValueError):
            TradeSignal(**{**self._base(), "stop_loss": 120.0, "take_profit": 120.0})
        with self.assertRaises(ValueError):
            TradeSignal(**{**self._base(), "stop_loss": 130.0, "take_profit": 120.0})

    def test_short_requires_stop_above_target(self) -> None:
        data = {**self._base(), "side": TradeSide.SHORT, "stop_loss": 110.0, "take_profit": 90.0}
        TradeSignal(**data)  # valid
        with self.assertRaises(ValueError):
            TradeSignal(**{**data, "stop_loss": 90.0, "take_profit": 110.0})
        with self.assertRaises(ValueError):
            TradeSignal(**{**data, "stop_loss": 100.0, "take_profit": 100.0})

    def test_signal_is_frozen(self) -> None:
        signal = TradeSignal(**self._base())
        with self.assertRaises(Exception):
            signal.stop_loss = 1.0


class TestPosition(unittest.TestCase):
    def test_position_fields(self) -> None:
        position = Position(
            symbol="BTC/USDT:USDT",
            side=TradeSide.LONG,
            entry_price=100.0,
            quantity=1.5,
            entry_timestamp_utc=datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC),
        )
        self.assertEqual(position.entry_price, 100.0)
        self.assertEqual(position.quantity, 1.5)


class TestExecutedTrade(unittest.TestCase):
    def test_pnl_long(self) -> None:
        ts = datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC)
        trade = ExecutedTrade(
            symbol="BTC/USDT:USDT",
            side=TradeSide.LONG,
            entry_price=100.0,
            exit_price=120.0,
            quantity=2.0,
            entry_timestamp_utc=ts,
            exit_timestamp_utc=ts,
            exit_reason=ExitReason.TAKE_PROFIT,
            gross_pnl=40.0,
            reference_entry_price=100.0,
            reference_exit_price=120.0,
            actual_entry_price=100.0,
            actual_exit_price=120.0,
            entry_fee=0.0,
            exit_fee=0.0,
            total_fees=0.0,
            net_pnl=40.0,
        )
        self.assertEqual(trade.realized_pnl, 40.0)
        self.assertEqual(trade.gross_pnl, 40.0)
        self.assertEqual(trade.net_pnl, 40.0)
        self.assertEqual(trade.total_fees, 0.0)

    def test_pnl_short(self) -> None:
        ts = datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC)
        trade = ExecutedTrade(
            symbol="BTC/USDT:USDT",
            side=TradeSide.SHORT,
            entry_price=100.0,
            exit_price=90.0,
            quantity=2.0,
            entry_timestamp_utc=ts,
            exit_timestamp_utc=ts,
            exit_reason=ExitReason.TAKE_PROFIT,
            gross_pnl=20.0,
            reference_entry_price=100.0,
            reference_exit_price=90.0,
            actual_entry_price=100.0,
            actual_exit_price=90.0,
            entry_fee=0.0,
            exit_fee=0.0,
            total_fees=0.0,
            net_pnl=20.0,
        )
        self.assertEqual(trade.realized_pnl, 20.0)
        self.assertEqual(trade.gross_pnl, 20.0)
        self.assertEqual(trade.net_pnl, 20.0)


class TestOpenPosition(unittest.TestCase):
    def test_open_position_unrealized_pnl(self) -> None:
        position = Position(
            symbol="BTC/USDT:USDT",
            side=TradeSide.SHORT,
            entry_price=100.0,
            quantity=1.0,
            entry_timestamp_utc=datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC),
        )
        open_position = OpenPosition(
            position=position,
            mark_price=90.0,
            mark_timestamp_utc=datetime.datetime(2024, 1, 15, 2, 0, 0, tzinfo=_UTC),
            unrealized_pnl=10.0,
        )
        self.assertEqual(open_position.unrealized_pnl, 10.0)


if __name__ == "__main__":
    unittest.main()
