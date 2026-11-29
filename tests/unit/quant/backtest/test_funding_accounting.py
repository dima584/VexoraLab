"""Unit tests for funding rate settlement accounting in BacktestEngine.

Tests that funding events are correctly applied to open positions,
affecting wallet balance, equity, and trade PnL.
"""

from __future__ import annotations

import datetime
import unittest

from vexora.data.contracts import ohlcv_row_from_dict
from vexora.quant.backtest import ZERO_COST_CONFIG
from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig
from vexora.quant.backtest.engine import BacktestEngine
from vexora.quant.backtest.errors import DataIntegrityError
from vexora.quant.backtest.models import TradeSide, TradeSignal

_UTC = datetime.timezone.utc
_SYMBOL = "BTC/USDT:USDT"


def _candle(
    index: int,
    open_: float,
    high: float,
    low: float,
    close: float,
    tf_minutes: int = 60,
):
    open_utc = datetime.datetime(2024, 1, 15, hour=index, tzinfo=_UTC)
    return ohlcv_row_from_dict(
        {
            "symbol": _SYMBOL,
            "open_utc": open_utc,
            "close_utc": open_utc + datetime.timedelta(hours=1),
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


def _funding_event(
    hour: int,
    funding_rate: float,
    mark_price: float,
) -> dict:
    return {
        "funding_time_utc": datetime.datetime(
            2024, 1, 15, hour, 0, 0, tzinfo=_UTC
        ),
        "funding_rate": funding_rate,
        "mark_price": mark_price,
    }


class TestFundingAccounting(unittest.TestCase):
    """Tests for funding settlement in the backtest engine."""

    def test_positive_rate_charges_long_credits_short(self) -> None:
        """Positive funding rate: LONG pays, SHORT receives.

        Candle 0: entry at 100.0, no exit (TP=115 not reached).
        Candle 1: funding settled at open (104.0), then TP at 115.0.
        """
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 115.0, 103.0, 112.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),  # At candle 1 open
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=115.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        trade = result.trades[0]
        # Funding PnL = -1 * 1.0 * 104.0 * 0.0001 = -0.0104 (LONG pays)
        self.assertAlmostEqual(trade.funding_pnl, -0.0104)
        # gross = (115.0 - 100.0) * 1.0 = 15.0
        # net = 15.0 + (-0.0104) = 14.9896
        self.assertAlmostEqual(trade.net_pnl, 14.9896)
        self.assertAlmostEqual(result.total_funding_pnl, -0.0104)
        self.assertEqual(result.funding_payments_count, 1)

    def test_positive_rate_credits_short(self) -> None:
        """Positive funding rate: SHORT receives payment."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 120.0, 95.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.SHORT,
                stop_loss=110.0,
                take_profit=50.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        trade = result.trades[0]
        # Funding PnL = -(-1) * 1.0 * 104.0 * 0.0001 = +0.0104 (SHORT receives)
        self.assertAlmostEqual(trade.funding_pnl, 0.0104)
        # SL hit at high=120.0 >= 110.0, exit at 110.0
        # gross = (100.0 - 110.0) * 1.0 = -10.0
        # net = -10.0 + 0.0104 = -9.9896
        self.assertAlmostEqual(trade.net_pnl, -9.9896)
        self.assertAlmostEqual(result.total_funding_pnl, 0.0104)

    def test_negative_rate_credits_long_charges_short(self) -> None:
        """Negative funding rate: LONG receives, SHORT pays."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 115.0, 103.0, 112.0),
        ]
        funding_events = [
            _funding_event(1, -0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=115.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        trade = result.trades[0]
        # Funding PnL = -1 * 1.0 * 104.0 * (-0.0001) = +0.0104 (LONG receives)
        self.assertAlmostEqual(trade.funding_pnl, 0.0104)
        self.assertAlmostEqual(result.total_funding_pnl, 0.0104)

    def test_no_funding_when_position_flat(self) -> None:
        """No funding payment when no position is open."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 120.0, 103.0, 118.0),
        ]
        funding_events = [
            _funding_event(0, 0.0001, 100.0),  # Before any position opened
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=110.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        self.assertEqual(result.total_funding_pnl, 0.0)
        self.assertEqual(result.funding_payments_count, 0)
        trade = result.trades[0]
        self.assertEqual(trade.funding_pnl, 0.0)

    def test_position_closed_before_funding_gets_no_payment(self) -> None:
        """Position closed at candle 0 (TP hit) gets no funding at candle 1."""
        candles = [
            _candle(0, 100.0, 115.0, 95.0, 104.0),  # TP=115 hit at candle 0
            _candle(1, 104.0, 120.0, 103.0, 118.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),  # At candle 1 open - position already closed
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=115.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        trade = result.trades[0]
        # Position exits at candle 0 (TP hit at high=115). No funding at
        # candle 1 because position is already closed.
        self.assertEqual(trade.funding_pnl, 0.0)
        self.assertEqual(result.total_funding_pnl, 0.0)
        self.assertEqual(result.funding_payments_count, 0)

    def test_no_funding_without_funding_events(self) -> None:
        """Running without funding_events produces unchanged results."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 120.0, 103.0, 118.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=120.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.total_funding_pnl, 0.0)
        self.assertEqual(result.funding_payments_count, 0)
        trade = result.trades[0]
        self.assertEqual(trade.funding_pnl, 0.0)
        self.assertEqual(trade.net_pnl, 20.0)

    def test_funding_affects_wallet_balance_and_equity(self) -> None:
        """Funding payment changes wallet balance and equity."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 115.0, 103.0, 112.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        # Equity snapshots should include cumulative_funding_pnl
        for snap in result.equity_curve:
            self.assertIsNotNone(snap.cumulative_funding_pnl)

        # Final equity should reflect funding payment
        self.assertAlmostEqual(result.total_funding_pnl, -0.0104)
        self.assertEqual(result.funding_payments_count, 1)

    def test_open_position_funding_in_unrealized_pnl(self) -> None:
        """Open position at end of data includes accumulated funding in unrealized PnL."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),  # Funding at candle 1 open
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertIsNotNone(result.open_position)
        # unrealized_pnl is pure mark-to-market: (107.0 - 100.0) * 1.0 = 7.0
        # Funding is tracked separately in funding_pnl.
        self.assertAlmostEqual(result.open_position.unrealized_pnl, 7.0)
        self.assertAlmostEqual(result.open_position.funding_pnl, -0.0104)
        # Total unrealized contribution = mark-to-market + funding
        self.assertAlmostEqual(
            result.open_position.unrealized_pnl + result.open_position.funding_pnl,
            6.9896,
        )

    def test_funding_at_candle_close_boundary(self) -> None:
        """Funding event at candle close boundary (next candle's open) is settled."""
        # Candle 0: 00:00-01:00, Candle 1: 01:00-02:00
        # Funding at 01:00 = candle 0 close = candle 1 open = boundary
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),  # Exactly at candle 0 close / candle 1 open
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertIsNotNone(result.open_position)
        # Funding settled at 01:00 boundary while position is open
        self.assertAlmostEqual(result.total_funding_pnl, -0.0104)
        self.assertEqual(result.funding_payments_count, 1)

    def test_funding_between_candle_boundaries_raises(self) -> None:
        """Funding event at 00:30 (inside candle 00:00-01:00) raises alignment error."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        # 00:30 is inside candle 0, not at any candle boundary
        funding_events = [
            {
                "funding_time_utc": datetime.datetime(
                    2024, 1, 15, 0, 30, 0, tzinfo=_UTC
                ),
                "funding_rate": 0.0001,
                "mark_price": 100.0,
            }
        ]

        with self.assertRaises(DataIntegrityError) as ctx:
            BacktestEngine(
                _SYMBOL,
                candles,
                cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
                portfolio_config=PortfolioConfig(
                    initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
                ),
                funding_events=funding_events,
            )
        self.assertIn("does not align", str(ctx.exception))

    def test_position_opened_at_funding_boundary_no_prior_settlement(self) -> None:
        """Position opened at funding boundary does not receive prior settlement.
        
        Funding at 01:00, position opened at 01:00 (same boundary).
        Funding is settled BEFORE entry processing, so the new position
        does not receive the funding at 01:00.
        """
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),  # At 01:00 boundary
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        # Signal at exactly 01:00 (candle 1 open = funding boundary)
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[1].open_utc,  # 01:00 = funding boundary
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertIsNotNone(result.open_position)
        # Position opened at 01:00 AFTER funding settled at 01:00,
        # so it should NOT receive the funding payment.
        self.assertEqual(result.total_funding_pnl, 0.0)
        self.assertEqual(result.funding_payments_count, 0)

    def test_open_position_funding_in_report(self) -> None:
        """Open position funding appears in the analytics report."""
        from vexora.quant.backtest.analytics import build_backtest_report

        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()
        report = build_backtest_report(result, timeframe_minutes=60)

        self.assertIsNotNone(report["open_position"])
        op = report["open_position"]
        self.assertIn("funding_pnl", op)
        self.assertIn("funding_payments_count", op)
        self.assertIn("unrealized_trading_pnl", op)
        self.assertAlmostEqual(op["funding_pnl"], -0.0104)
        self.assertEqual(op["funding_payments_count"], 1)

    def test_no_duplicate_settlement(self) -> None:
        """Each funding event is settled at most once."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
            _candle(2, 107.0, 110.0, 102.0, 109.0),
        ]
        # One funding event at 01:00
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        # Only 1 funding payment even though position is open across 3 candles
        self.assertEqual(result.funding_payments_count, 1)
        self.assertEqual(len(result.trades), 0)  # Still open

    def test_accounting_reconciliation_identity(self) -> None:
        """final_equity - initial_balance = realized_gross + unrealized_gross - fees + funding."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        # Reconciliation: final_equity - initial_balance
        # = realized_gross_pnl + unrealized_gross_pnl - total_fees + total_funding_pnl
        expected = (
            result.realized_gross_pnl
            + result.unrealized_gross_pnl
            - result.total_fees
            + result.total_funding_pnl
        )
        actual = result.final_equity - 1000.0
        self.assertAlmostEqual(expected, actual, places=6)

    def test_zero_funding_unchanged_results(self) -> None:
        """Zero-funding backtests produce identical results to no-funding."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]

        # Without funding
        engine_no_funding = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
        )
        engine_no_funding.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=108.0,
                quantity=1.0,
            )
        )
        result_no_funding = engine_no_funding.run()

        # With zero-rate funding events
        engine_with_funding = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=[
                _funding_event(1, 0.0, 104.0),  # Zero rate = no effect
            ],
        )
        engine_with_funding.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=108.0,
                quantity=1.0,
            )
        )
        result_with_funding = engine_with_funding.run()

        self.assertEqual(
            result_no_funding.total_net_pnl, result_with_funding.total_net_pnl
        )
        self.assertEqual(
            result_no_funding.total_fees, result_with_funding.total_fees
        )
        self.assertEqual(result_with_funding.total_funding_pnl, 0.0)
        self.assertEqual(result_with_funding.funding_payments_count, 1)

    def test_millisecond_funding_timestamp_preserved(self) -> None:
        """Exact Binance funding timestamp (with millisecond precision) is
        preserved and not silently truncated."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        # Funding at 01:00:00.001 (millisecond precision)
        funding_events = [
            {
                "funding_time_utc": datetime.datetime(
                    2024, 1, 15, 1, 0, 0, 1000, tzinfo=_UTC
                ),
                "funding_rate": 0.0001,
                "mark_price": 104.0,
            }
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        # Exact timestamp is preserved (not truncated to 01:00:00.000000)
        self.assertEqual(
            funding_events[0]["funding_time_utc"].microsecond, 1000
        )
        # Funding settled at 01:00 boundary (second-precision matching)
        self.assertEqual(result.funding_payments_count, 1)
        self.assertAlmostEqual(result.total_funding_pnl, -0.0104)

    def test_timing_policy_documented(self) -> None:
        """BacktestEngine.timing_policy is explicitly documented."""
        self.assertIsInstance(BacktestEngine.timing_policy, str)
        self.assertGreater(len(BacktestEngine.timing_policy), 50)
        self.assertIn("second precision", BacktestEngine.timing_policy)
        self.assertIn("second precision", BacktestEngine.timing_policy.lower())

    def test_entry_at_boundary_funding_at_plus_1ms(self) -> None:
        """Entry at candle boundary (01:00:00) followed by funding at +1ms
        (01:00:00.001). Funding is settled at the boundary BEFORE entry
        evaluation, so the newly opened position does NOT receive the
        funding payment at that boundary."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            {
                "funding_time_utc": datetime.datetime(
                    2024, 1, 15, 1, 0, 0, 1000, tzinfo=_UTC
                ),
                "funding_rate": 0.0001,
                "mark_price": 104.0,
            }
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        # Signal at exactly 01:00:00 (candle 1 open = funding boundary)
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[1].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 0)
        self.assertIsNotNone(result.open_position)
        # Position opened at 01:00:00 AFTER funding settled at 01:00:00.001,
        # so it does NOT receive the funding payment.
        self.assertEqual(result.total_funding_pnl, 0.0)
        self.assertEqual(result.funding_payments_count, 0)

    def test_no_duplicate_funding_settlement(self) -> None:
        """Each funding event is settled at most once, even when multiple
        candles share the same boundary timestamp."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
            _candle(2, 107.0, 110.0, 102.0, 109.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),  # Single funding at 01:00
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.funding_payments_count, 1)
        self.assertAlmostEqual(result.total_funding_pnl, -0.0104)

    def test_total_net_pnl_includes_open_position(self) -> None:
        """total_net_pnl includes open-position contribution
        (mark-to-market + funding)."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertIsNotNone(result.open_position)
        # total_net_pnl = final_equity - initial_balance
        # = 0 (no closed trades) + 7.0 (mark-to-market) - 0 (fees) + (-0.0104) (funding)
        # = 6.9896
        self.assertAlmostEqual(result.total_net_pnl, 6.9896)
        self.assertAlmostEqual(result.realized_net_pnl, 0.0)
        self.assertAlmostEqual(result.open_position.unrealized_pnl, 7.0)

    def test_realized_net_pnl_separately_available(self) -> None:
        """realized_net_pnl is available separately from total_net_pnl."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 115.0, 103.0, 112.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=115.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        self.assertEqual(result.trade_count, 1)
        self.assertIsNone(result.open_position)
        # realized_net_pnl = 15.0 - 0.0104 = 14.9896
        self.assertAlmostEqual(result.realized_net_pnl, 14.9896)
        self.assertAlmostEqual(result.total_net_pnl, 14.9896)

    def test_accounting_reconciliation_identity(self) -> None:
        """final_equity - initial_balance = realized_gross_pnl +
        unrealized_gross_pnl - total_fees + total_funding_pnl."""
        candles = [
            _candle(0, 100.0, 105.0, 95.0, 104.0),
            _candle(1, 104.0, 108.0, 103.0, 107.0),
        ]
        funding_events = [
            _funding_event(1, 0.0001, 104.0),
        ]

        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
            funding_events=funding_events,
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=candles[0].open_utc,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=200.0,
                quantity=1.0,
            )
        )
        result = engine.run()

        reconciled = (
            result.realized_gross_pnl
            + result.unrealized_gross_pnl
            - result.total_fees
            + result.total_funding_pnl
        )
        actual = result.final_equity - 1000.0
        self.assertAlmostEqual(reconciled, actual, places=6)


if __name__ == "__main__":
    unittest.main()
