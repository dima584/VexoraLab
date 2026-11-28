"""Unit tests for vexora.quant.backtest trading costs & portfolio accounting.

Phase 1.0 — Task 1.2.

All tests use synthetic OHLCV data. No exchange API calls.
"""

from __future__ import annotations

import datetime
import unittest

from vexora.data.contracts import ohlcv_row_from_dict
from vexora.quant.backtest import (
    BacktestEngine,
    DataIntegrityError,
    DEFAULT_PORTFOLIO_CONFIG,
    ZERO_COST_CONFIG,
)
from vexora.quant.backtest.models import (
    EquitySnapshot,
    ExitReason,
    RejectedSignal,
    TradeSignal,
    TradeSide,
)

_UTC = datetime.timezone.utc
_START = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
_SYMBOL = "BTC/USDT:USDT"
_TF = 60

# Research assumptions (configurable, not live exchange claims).
_FEE_RATE = 0.0004
_SLIPPAGE_RATE = 0.0005


def _candle(
    index: int,
    open_: float,
    high: float,
    low: float,
    close: float,
    tf_minutes: int = _TF,
) -> object:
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


def _config(
    *,
    taker_fee_rate: float = _FEE_RATE,
    slippage_rate: float = _SLIPPAGE_RATE,
    initial_balance: float = 1000.0,
    leverage: float = 1.0,
    max_margin_utilization: float = 0.60,
):
    from vexora.quant.backtest import PortfolioConfig, TradingCostConfig

    return TradingCostConfig(taker_fee_rate, slippage_rate), PortfolioConfig(
        initial_balance=initial_balance,
        leverage=leverage,
        max_margin_utilization=max_margin_utilization,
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


class TestConfigValidation(unittest.TestCase):
    def test_trading_cost_config_negative_rate_rejected(self) -> None:
        from vexora.quant.backtest import TradingCostConfig

        with self.assertRaises(ValueError):
            TradingCostConfig(taker_fee_rate=-0.001, slippage_rate=0.0005)
        with self.assertRaises(ValueError):
            TradingCostConfig(taker_fee_rate=0.0004, slippage_rate=float("nan"))

    def test_portfolio_config_validation(self) -> None:
        from vexora.quant.backtest import PortfolioConfig

        with self.assertRaises(ValueError):
            PortfolioConfig(initial_balance=-100.0)
        with self.assertRaises(ValueError):
            PortfolioConfig(leverage=0.0)
        with self.assertRaises(ValueError):
            PortfolioConfig(leverage=float("inf"))
        with self.assertRaises(ValueError):
            PortfolioConfig(max_margin_utilization=0.0)
        with self.assertRaises(ValueError):
            PortfolioConfig(max_margin_utilization=1.5)
        # Valid defaults.
        cfg = DEFAULT_PORTFOLIO_CONFIG
        self.assertEqual(cfg.initial_balance, 1000.0)
        self.assertEqual(cfg.leverage, 1.0)
        self.assertEqual(cfg.max_margin_utilization, 0.60)

    def test_zero_cost_config(self) -> None:
        self.assertEqual(ZERO_COST_CONFIG.taker_fee_rate, 0.0)
        self.assertEqual(ZERO_COST_CONFIG.slippage_rate, 0.0)


class TestLongCosts(unittest.TestCase):
    def test_long_entry_exit_fees_and_net_pnl(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 120.0, 95.0, 110.0),
            _candle(1, 110.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        trade = result.trades[0]
        # Entry: buy, marked up. Exit: sell, marked down.
        self.assertAlmostEqual(trade.reference_entry_price, 100.0)
        self.assertAlmostEqual(trade.actual_entry_price, 100.0 * 1.0005)  # 100.05
        self.assertAlmostEqual(trade.reference_exit_price, 120.0)
        self.assertAlmostEqual(trade.actual_exit_price, 120.0 * (1 - 0.0005))  # 119.94
        self.assertEqual(trade.entry_price, trade.actual_entry_price)
        self.assertEqual(trade.exit_price, trade.actual_exit_price)

        self.assertAlmostEqual(trade.entry_fee, 100.05 * 0.0004)
        self.assertAlmostEqual(trade.exit_fee, 119.94 * 0.0004)
        self.assertAlmostEqual(trade.total_fees, trade.entry_fee + trade.exit_fee)

        self.assertAlmostEqual(trade.gross_pnl, (119.94 - 100.05) * 1.0)
        self.assertAlmostEqual(
            trade.net_pnl, trade.gross_pnl - trade.entry_fee - trade.exit_fee
        )
        self.assertAlmostEqual(trade.net_pnl, trade.gross_pnl - trade.total_fees)

        self.assertAlmostEqual(result.total_net_pnl, trade.net_pnl)
        self.assertAlmostEqual(result.total_fees, trade.total_fees)
        self.assertEqual(trade.exit_reason, ExitReason.TAKE_PROFIT)
        self.assertIsNone(result.open_position)


class TestShortCosts(unittest.TestCase):
    def test_short_entry_exit_fees_and_net_pnl(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 104.0, 96.0, 100.0),
            _candle(1, 100.0, 108.0, 88.0, 95.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.SHORT, 110.0, 90.0))
        result = engine.run()

        trade = result.trades[0]
        # Entry: sell, marked down. Exit: buy, marked up.
        self.assertAlmostEqual(trade.reference_entry_price, 100.0)
        self.assertAlmostEqual(trade.actual_entry_price, 100.0 * (1 - 0.0005))  # 99.95
        self.assertAlmostEqual(trade.reference_exit_price, 90.0)
        self.assertAlmostEqual(trade.actual_exit_price, 90.0 * (1 + 0.0005))  # 90.045
        self.assertEqual(trade.entry_price, trade.actual_entry_price)
        self.assertEqual(trade.exit_price, trade.actual_exit_price)

        self.assertAlmostEqual(trade.entry_fee, 99.95 * 0.0004)
        self.assertAlmostEqual(trade.exit_fee, 90.045 * 0.0004)
        self.assertAlmostEqual(trade.gross_pnl, (99.95 - 90.045) * 1.0)
        self.assertAlmostEqual(
            trade.net_pnl, trade.gross_pnl - trade.entry_fee - trade.exit_fee
        )
        self.assertEqual(trade.exit_reason, ExitReason.TAKE_PROFIT)


class TestAdverseSlippageDirection(unittest.TestCase):
    def test_buy_slippage_marks_up(self) -> None:
        cost_cfg, port_cfg = _config()
        # LONG entry is a buy: actual fill above the reference open.
        # Position stays open (no SL/TP hit on the single candle).
        candles = [_candle(0, 100.0, 110.0, 95.0, 105.0)]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0))
        result = engine.run()
        self.assertEqual(result.trade_count, 0)
        self.assertIsNotNone(result.open_position)
        self.assertGreater(result.open_position.position.entry_price, 100.0)
        self.assertEqual(result.open_position.position.entry_price, 100.0 * 1.0005)

    def test_sell_slippage_marks_down(self) -> None:
        cost_cfg, port_cfg = _config()
        # LONG exit is a sell: actual fill below the reference target.
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 105.0),
            _candle(1, 105.0, 125.0, 102.0, 120.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0))
        result = engine.run()
        self.assertLess(result.trades[0].actual_exit_price, 120.0)
        self.assertEqual(result.trades[0].exit_price, 120.0 * (1 - 0.0005))

    def test_short_entry_sell_marks_down(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [_candle(0, 100.0, 104.0, 96.0, 100.0)]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.SHORT, 110.0, 90.0))
        result = engine.run()
        self.assertEqual(result.trade_count, 0)
        self.assertIsNotNone(result.open_position)
        self.assertLess(result.open_position.position.entry_price, 100.0)
        self.assertEqual(result.open_position.position.entry_price, 100.0 * (1 - 0.0005))

    def test_short_exit_buy_marks_up(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 104.0, 96.0, 100.0),
            _candle(1, 100.0, 102.0, 88.0, 95.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.SHORT, 110.0, 90.0))
        result = engine.run()
        self.assertGreater(result.trades[0].actual_exit_price, 90.0)
        self.assertEqual(result.trades[0].exit_price, 90.0 * (1 + 0.0005))


class TestFeeDeductionFromWallet(unittest.TestCase):
    def test_entry_fee_deducted_from_balance(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 115.0, 105.0, 112.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0))
        result = engine.run()

        # After entry on C0: balance = initial - entry fee (margin reserved,
        # not deducted).
        entry_fee = 100.0 * 1.0005 * 0.0004
        self.assertAlmostEqual(result.equity_curve[1].wallet_balance, 1000.0 - entry_fee)
        self.assertAlmostEqual(result.equity_curve[1].used_margin, 100.0 * 1.0005)
        # Position never exits: balance unchanged after entry.
        self.assertAlmostEqual(result.final_wallet_balance, 1000.0 - entry_fee)
        self.assertAlmostEqual(result.final_used_margin, 100.0 * 1.0005)


class TestRealizedVsUnrealizedPnl(unittest.TestCase):
    def test_realized_on_exit_unrealized_while_open(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 115.0, 95.0, 110.0),
            _candle(1, 110.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0))
        result = engine.run()

        # After C0: position open, unrealized marked at C0 close (110).
        snap_c0 = result.equity_curve[1]
        self.assertEqual(snap_c0.realized_pnl, 0.0)
        self.assertAlmostEqual(snap_c0.unrealized_pnl, (110.0 - 100.05) * 1.0)
        self.assertAlmostEqual(snap_c0.equity, snap_c0.wallet_balance + snap_c0.unrealized_pnl)

        # After C1: trade closed at TP.
        snap_c1 = result.equity_curve[2]
        self.assertEqual(snap_c1.unrealized_pnl, 0.0)
        self.assertAlmostEqual(snap_c1.realized_pnl, result.trades[0].net_pnl)
        self.assertAlmostEqual(
            snap_c1.wallet_balance, 1000.0 + result.trades[0].net_pnl
        )


class TestInitialMarginAndLeverage(unittest.TestCase):
    def test_initial_margin_reserved_not_deducted(self) -> None:
        cost_cfg, port_cfg = _config(leverage=2.0)
        candles = [_candle(0, 100.0, 110.0, 95.0, 105.0)]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        # qty=10 -> notional ~1000.5, margin with leverage 2 = ~500.25.
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0, quantity=10.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertIsNotNone(result.open_position)
        actual_entry = 100.0 * 1.0005
        expected_margin = actual_entry * 10.0 / 2.0
        self.assertAlmostEqual(result.final_used_margin, expected_margin)
        # Balance only deducted by the entry fee, not the margin.
        self.assertAlmostEqual(
            result.final_wallet_balance,
            1000.0 - actual_entry * 10.0 * 0.0004,
        )
        self.assertEqual(result.final_used_margin, expected_margin)

    def test_leverage_does_not_multiply_pnl(self) -> None:
        cost_cfg, port_cfg = _config(leverage=10.0)
        candles = [
            _candle(0, 100.0, 120.0, 95.0, 110.0),
            _candle(1, 110.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0, quantity=1.0))
        result = engine.run()

        trade = result.trades[0]
        # PnL is price difference * quantity, independent of leverage.
        self.assertAlmostEqual(trade.gross_pnl, (119.94 - 100.05) * 1.0)


class TestAvailableMargin(unittest.TestCase):
    def test_available_margin_equals_equity_minus_used_margin(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [_candle(0, 100.0, 110.0, 95.0, 105.0)]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0))
        result = engine.run()

        snap = result.equity_curve[1]
        actual_entry = 100.0 * 1.0005
        entry_fee = actual_entry * 0.0004
        balance = 1000.0 - entry_fee
        used_margin = actual_entry
        unrealized = (105.0 - actual_entry) * 1.0
        equity = balance + unrealized
        self.assertAlmostEqual(snap.wallet_balance, balance)
        self.assertAlmostEqual(snap.used_margin, used_margin)
        self.assertAlmostEqual(snap.equity, equity)
        self.assertAlmostEqual(snap.available_margin, equity - used_margin)
        self.assertAlmostEqual(result.final_available_margin, equity - used_margin)


class TestMaximumMarginUtilization(unittest.TestCase):
    def test_required_margin_above_max_utilization_is_rejected(self) -> None:
        # balance=1000, max_util=0.60 -> max margin 600. notional=700 -> margin 700.
        cost_cfg, port_cfg = _config(leverage=1.0)
        candles = [_candle(0, 100.0, 110.0, 95.0, 105.0)]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0, quantity=7.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertEqual(len(result.rejected_signals), 1)
        rej = result.rejected_signals[0]
        self.assertIsInstance(rej, RejectedSignal)
        self.assertIn("maximum margin utilization", rej.reason)
        self.assertIsNone(result.open_position)

    def test_with_higher_leverage_position_is_accepted(self) -> None:
        # Same notional, leverage 2 -> margin 350 < 600 -> accepted.
        cost_cfg, port_cfg = _config(leverage=2.0)
        candles = [_candle(0, 100.0, 110.0, 95.0, 105.0)]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0, quantity=7.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertEqual(len(result.rejected_signals), 0)
        self.assertIsNotNone(result.open_position)


class TestInsufficientCapitalRejection(unittest.TestCase):
    def test_required_margin_above_available_balance_is_rejected(self) -> None:
        # balance=1000, notional=1500 -> margin 1500 > available 1000.
        cost_cfg, port_cfg = _config(leverage=1.0)
        candles = [_candle(0, 100.0, 110.0, 95.0, 105.0)]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0, quantity=15.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertEqual(len(result.rejected_signals), 1)
        rej = result.rejected_signals[0]
        self.assertIn("insufficient margin", rej.reason)
        self.assertIsNone(result.open_position)
        self.assertEqual(result.final_wallet_balance, 1000.0)
        self.assertEqual(result.final_used_margin, 0.0)


class TestEquityCurveSnapshots(unittest.TestCase):
    def test_initial_and_per_candle_snapshots(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 115.0, 105.0, 112.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0))
        result = engine.run()

        # Initial + one snapshot per candle.
        self.assertEqual(len(result.equity_curve), 1 + len(candles))
        # Initial snapshot.
        init = result.equity_curve[0]
        self.assertEqual(init.timestamp_utc, candles[0].open_utc)
        self.assertEqual(init.wallet_balance, 1000.0)
        self.assertEqual(init.equity, 1000.0)
        self.assertEqual(init.realized_pnl, 0.0)
        self.assertEqual(init.unrealized_pnl, 0.0)
        self.assertEqual(init.used_margin, 0.0)
        self.assertEqual(init.available_margin, 1000.0)
        self.assertEqual(init.cumulative_fees, 0.0)
        # All timestamps UTC-aware.
        for snap in result.equity_curve:
            self.assertIsInstance(snap, EquitySnapshot)
            self.assertIsNotNone(snap.timestamp_utc.tzinfo)

    def test_open_position_marked_at_each_close(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 115.0, 105.0, 112.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0))
        result = engine.run()

        self.assertIsNotNone(result.open_position)
        # Marked at last close (112).
        self.assertAlmostEqual(result.open_position.mark_price, 112.0)
        self.assertEqual(result.open_position.mark_timestamp_utc, candles[1].close_utc)
        actual_entry = 100.0 * 1.0005
        self.assertAlmostEqual(
            result.open_position.unrealized_pnl, (112.0 - actual_entry) * 1.0
        )


class TestOpenPositionEndOfDataNotClosed(unittest.TestCase):
    def test_open_position_reported_with_unrealized_pnl(self) -> None:
        cost_cfg, port_cfg = _config()
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 115.0, 105.0, 112.0),
        ]
        engine = BacktestEngine(
            _SYMBOL, candles, cost_config=cost_cfg, portfolio_config=port_cfg
        )
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 200.0))
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertIsNotNone(result.open_position)
        # Balance reflects only the entry fee; unrealized is not realized.
        entry_fee = 100.0 * 1.0005 * 0.0004
        self.assertAlmostEqual(result.final_wallet_balance, 1000.0 - entry_fee)
        self.assertEqual(result.total_realized_pnl, 0.0)
        self.assertNotEqual(result.open_position.unrealized_pnl, 0.0)


class TestZeroCostPreservesTask1Behavior(unittest.TestCase):
    def test_zero_cost_matches_frictionless_execution(self) -> None:
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(_SYMBOL, candles, cost_config=ZERO_COST_CONFIG)
        engine.submit_signal(_signal(0, TradeSide.LONG, 90.0, 120.0))
        result = engine.run()

        trade = result.trades[0]
        self.assertEqual(trade.entry_price, 100.0)
        self.assertEqual(trade.exit_price, 120.0)
        self.assertEqual(trade.reference_entry_price, 100.0)
        self.assertEqual(trade.reference_exit_price, 120.0)
        self.assertEqual(trade.actual_entry_price, 100.0)
        self.assertEqual(trade.actual_exit_price, 120.0)
        self.assertEqual(trade.entry_fee, 0.0)
        self.assertEqual(trade.exit_fee, 0.0)
        self.assertEqual(trade.total_fees, 0.0)
        self.assertEqual(trade.gross_pnl, 20.0)
        self.assertEqual(trade.net_pnl, 20.0)
        self.assertEqual(result.total_fees, 0.0)
        self.assertEqual(result.total_net_pnl, 20.0)
        self.assertEqual(result.final_wallet_balance, 1020.0)
        self.assertIsNone(result.open_position)


class TestDataIntegrityUnchanged(unittest.TestCase):
    def test_empty_candles_rejected(self) -> None:
        cost_cfg, port_cfg = _config()
        with self.assertRaises(DataIntegrityError):
            BacktestEngine(_SYMBOL, [], cost_config=cost_cfg, portfolio_config=port_cfg)


if __name__ == "__main__":
    unittest.main()
