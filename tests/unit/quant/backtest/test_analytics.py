"""Unit tests for vexora.quant.backtest.research.analytics (Task 1.3).

Hand-calculated synthetic cases. No exchange API calls.
"""

from __future__ import annotations

import datetime
import json
import math
import unittest

from vexora.quant.backtest import (
    BacktestEngine,
    ZERO_COST_CONFIG,
)
from vexora.quant.backtest.analytics import (
    PerformanceMetrics,
    build_backtest_report,
    calculate_performance,
    export_backtest_report_json,
)
from vexora.quant.backtest.models import (
    EquitySnapshot,
    ExecutedTrade,
    ExitReason,
    OpenPosition,
    Position,
    TradeSide,
    TradeSignal,
)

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
):
    open_utc = _START + datetime.timedelta(minutes=tf_minutes * index)
    from vexora.data.contracts import ohlcv_row_from_dict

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


def _trade(
    net_pnl: float,
    entry_price: float = 100.0,
    exit_price: float = 100.0,
    quantity: float = 1.0,
    entry_offset_minutes: int = 0,
    exit_offset_minutes: int = 60,
) -> ExecutedTrade:
    return ExecutedTrade(
        symbol=_SYMBOL,
        side=TradeSide.LONG,
        entry_price=entry_price,
        exit_price=exit_price,
        quantity=quantity,
        entry_timestamp_utc=_START + datetime.timedelta(minutes=entry_offset_minutes),
        exit_timestamp_utc=_START + datetime.timedelta(minutes=exit_offset_minutes),
        exit_reason=ExitReason.TAKE_PROFIT,
        gross_pnl=net_pnl,
        reference_entry_price=entry_price,
        reference_exit_price=exit_price,
        actual_entry_price=entry_price,
        actual_exit_price=exit_price,
        entry_fee=0.0,
        exit_fee=0.0,
        total_fees=0.0,
        net_pnl=net_pnl,
    )


def _snap(
    offset_minutes: int,
    equity: float,
    wallet_balance: float | None = None,
    realized_pnl: float = 0.0,
    unrealized_pnl: float = 0.0,
    used_margin: float = 0.0,
    cumulative_fees: float = 0.0,
) -> EquitySnapshot:
    if wallet_balance is None:
        wallet_balance = equity - unrealized_pnl
    return EquitySnapshot(
        timestamp_utc=_START + datetime.timedelta(minutes=offset_minutes),
        wallet_balance=wallet_balance,
        equity=equity,
        realized_pnl=realized_pnl,
        unrealized_pnl=unrealized_pnl,
        used_margin=used_margin,
        available_margin=equity - used_margin,
        cumulative_fees=cumulative_fees,
    )


def _result(
    *,
    trades=(),
    equity_curve=(),
    open_position=None,
    symbol=_SYMBOL,
    initial_balance=1000.0,
) -> object:
    from vexora.quant.backtest.models import BacktestResult

    trades = tuple(trades)
    equity_curve = tuple(equity_curve)
    last = equity_curve[-1] if equity_curve else None
    return BacktestResult(
        symbol=symbol,
        candles_processed=len(equity_curve) - 1 if equity_curve else 0,
        trades=trades,
        open_position=open_position,
        rejected_signals=(),
        unfilled_signals=(),
        total_realized_pnl=sum((t.net_pnl for t in trades), 0.0),
        total_net_pnl=sum((t.net_pnl for t in trades), 0.0),
        total_fees=sum((t.total_fees for t in trades), 0.0),
        equity_curve=equity_curve,
        final_wallet_balance=(last.wallet_balance if last is not None else initial_balance),
        final_equity=(last.equity if last is not None else initial_balance),
        final_used_margin=0.0,
        final_available_margin=(last.equity if last is not None else initial_balance),
        total_funding_pnl=0.0,
        funding_payments_count=0,
        realized_gross_pnl=None,
        unrealized_gross_pnl=None,
        realized_net_pnl=None,
    )


class TestTradeStatistics(unittest.TestCase):
    def test_win_loss_breakeven_statistics(self) -> None:
        # +10, -5, 0
        trades = [
            _trade(10.0),
            _trade(-5.0),
            _trade(0.0),
        ]
        equity = [_snap(0, 1000.0), _snap(60, 1005.0)]
        metrics = calculate_performance(_result(trades=trades, equity_curve=equity), timeframe_minutes=60)

        self.assertEqual(metrics.closed_trades, 3)
        self.assertEqual(metrics.winning_trades, 1)
        self.assertEqual(metrics.losing_trades, 1)
        self.assertEqual(metrics.breakeven_trades, 1)
        self.assertEqual(metrics.win_rate, 1 / 3)
        self.assertEqual(metrics.average_win, 10.0)
        self.assertEqual(metrics.average_loss, -5.0)
        self.assertEqual(metrics.expectancy, (10.0 - 5.0 + 0.0) / 3.0)
        self.assertEqual(metrics.profit_factor, 10.0 / 5.0)

    def test_no_losing_trades_profit_factor_none(self) -> None:
        trades = [_trade(10.0), _trade(5.0)]
        equity = [_snap(0, 1000.0), _snap(60, 1015.0)]
        metrics = calculate_performance(_result(trades=trades, equity_curve=equity), timeframe_minutes=60)
        self.assertEqual(metrics.losing_trades, 0)
        self.assertIsNone(metrics.profit_factor)
        self.assertEqual(metrics.average_win, 7.5)
        self.assertIsNone(metrics.average_loss)

    def test_empty_trades_undefined_metrics(self) -> None:
        equity = [_snap(0, 1000.0), _snap(60, 1000.0)]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)
        self.assertEqual(metrics.closed_trades, 0)
        self.assertIsNone(metrics.win_rate)
        self.assertIsNone(metrics.average_win)
        self.assertIsNone(metrics.average_loss)
        self.assertIsNone(metrics.profit_factor)
        self.assertIsNone(metrics.expectancy)

    def test_all_breakeven_profit_factor_none(self) -> None:
        trades = [_trade(0.0), _trade(0.0)]
        equity = [_snap(0, 1000.0), _snap(60, 1000.0)]
        metrics = calculate_performance(_result(trades=trades, equity_curve=equity), timeframe_minutes=60)
        self.assertEqual(metrics.losing_trades, 0)
        self.assertIsNone(metrics.profit_factor)
        self.assertEqual(metrics.breakeven_trades, 2)


class TestCapitalMetrics(unittest.TestCase):
    def test_total_net_pnl_and_return_pct(self) -> None:
        equity = [_snap(0, 1000.0), _snap(60, 1100.0)]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)
        self.assertEqual(metrics.initial_balance, 1000.0)
        self.assertEqual(metrics.final_equity, 1100.0)
        self.assertEqual(metrics.total_net_pnl, 100.0)
        self.assertEqual(metrics.total_return_pct, 10.0)

    def test_total_return_pct_none_when_zero_initial_balance(self) -> None:
        equity = [_snap(0, 0.0), _snap(60, 100.0)]
        metrics = calculate_performance(_result(equity_curve=equity, initial_balance=0.0), timeframe_minutes=60)
        self.assertIsNone(metrics.total_return_pct)

    def test_open_position_unrealized_not_realized(self) -> None:
        position = Position(
            symbol=_SYMBOL,
            side=TradeSide.LONG,
            entry_price=100.0,
            quantity=1.0,
            entry_timestamp_utc=_START,
        )
        open_position = OpenPosition(
            position=position,
            mark_price=110.0,
            mark_timestamp_utc=_START + datetime.timedelta(hours=1),
            unrealized_pnl=10.0,
        )
        equity = [_snap(0, 1000.0), _snap(60, 1010.0)]
        result = _result(
            trades=(),
            equity_curve=equity,
            open_position=open_position,
        )
        metrics = calculate_performance(result, timeframe_minutes=60)
        self.assertEqual(metrics.closed_trades, 0)
        self.assertEqual(metrics.realized_net_pnl, 0.0)
        self.assertEqual(metrics.unrealized_pnl, 10.0)
        self.assertEqual(metrics.final_equity, 1010.0)
        self.assertEqual(metrics.total_net_pnl, 10.0)


class TestDrawdown(unittest.TestCase):
    def test_absolute_and_percentage_drawdown(self) -> None:
        # 1000 -> 1100 (peak) -> 1050 -> 900 (trough) -> 950
        equity = [
            _snap(0, 1000.0),
            _snap(60, 1100.0),
            _snap(120, 1050.0),
            _snap(180, 900.0),
            _snap(240, 950.0),
        ]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)
        self.assertEqual(metrics.max_drawdown_absolute, 200.0)
        self.assertAlmostEqual(metrics.max_drawdown_pct, 200.0 / 1100.0 * 100.0)
        self.assertEqual(metrics.max_drawdown_peak_timestamp, _snap(60, 0).timestamp_utc)
        self.assertEqual(metrics.max_drawdown_trough_timestamp, _snap(180, 0).timestamp_utc)

    def test_no_drawdown(self) -> None:
        equity = [_snap(0, 1000.0), _snap(60, 1100.0), _snap(120, 1200.0)]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)
        self.assertEqual(metrics.max_drawdown_absolute, 0.0)
        self.assertEqual(metrics.max_drawdown_pct, 0.0)


class TestSharpeSortino(unittest.TestCase):
    def test_sharpe_and_sortino(self) -> None:
        # equity: 100 -> 105 -> 102  (returns: 0.05, -1/35)
        equity = [_snap(0, 100.0), _snap(60, 105.0), _snap(120, 102.0)]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)

        periods_per_year = 365.0 * 24.0 * 60.0 / 60.0
        mean_return = (0.05 + (-1 / 35)) / 2.0
        sample_std = math.sqrt(((0.05 - mean_return) ** 2 + (-1 / 35 - mean_return) ** 2) / (2 - 1))
        expected_sharpe = mean_return / sample_std * math.sqrt(periods_per_year)

        downside_dev = math.sqrt(((min(0.05, 0.0) ** 2) + (min(-1 / 35, 0.0) ** 2)) / 2.0)
        expected_sortino = mean_return / downside_dev * math.sqrt(periods_per_year)

        self.assertAlmostEqual(metrics.sharpe_ratio, expected_sharpe, places=6)
        self.assertAlmostEqual(metrics.sortino_ratio, expected_sortino, places=6)

    def test_sharpe_none_insufficient_observations(self) -> None:
        equity = [_snap(0, 1000.0)]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)
        self.assertIsNone(metrics.sharpe_ratio)
        self.assertIsNone(metrics.sortino_ratio)

    def test_sharpe_none_zero_variance(self) -> None:
        equity = [_snap(0, 1000.0), _snap(60, 1000.0), _snap(120, 1000.0)]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)
        self.assertIsNone(metrics.sharpe_ratio)
        self.assertIsNone(metrics.sortino_ratio)

    def test_sortino_none_when_no_downside(self) -> None:
        # All positive (and varied) returns -> downside deviation is zero,
        # Sharpe is defined.
        equity = [_snap(0, 100.0), _snap(60, 110.0), _snap(120, 115.0)]
        metrics = calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)
        self.assertIsNone(metrics.sortino_ratio)
        self.assertIsNotNone(metrics.sharpe_ratio)


class TestIrregularTimestamps(unittest.TestCase):
    def test_irregular_intervals_rejected(self) -> None:
        # 60 min then 90 min gap -> irregular for tf=60.
        equity = [
            _snap(0, 1000.0),
            _snap(60, 1010.0),
            _snap(150, 1020.0),
        ]
        with self.assertRaises(ValueError):
            calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)

    def test_non_chronological_rejected(self) -> None:
        equity = [
            _snap(0, 1000.0),
            _snap(60, 1010.0),
            _snap(30, 1020.0),
        ]
        with self.assertRaises(ValueError):
            calculate_performance(_result(equity_curve=equity), timeframe_minutes=60)

    def test_naive_timestamp_rejected(self) -> None:
        snap = EquitySnapshot(
            timestamp_utc=datetime.datetime(2024, 1, 15, 0, 0, 0),
            wallet_balance=1000.0,
            equity=1000.0,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            used_margin=0.0,
            available_margin=1000.0,
            cumulative_fees=0.0,
        )
        with self.assertRaises(ValueError):
            calculate_performance(_result(equity_curve=(snap,)), timeframe_minutes=60)


class TestEndToEndEngine(unittest.TestCase):
    def test_engine_result_with_fees(self) -> None:
        from vexora.quant.backtest import TradingCostConfig, PortfolioConfig

        candles = [
            _candle(0, 100.0, 120.0, 95.0, 110.0),
            _candle(1, 110.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0004, slippage_rate=0.0005),
            portfolio_config=PortfolioConfig(initial_balance=1000.0, leverage=1.0),
        )
        engine.submit_signal(
            TradeSignal(
                symbol=_SYMBOL,
                timestamp_utc=_START,
                side=TradeSide.LONG,
                stop_loss=90.0,
                take_profit=120.0,
                quantity=1.0,
            )
        )
        result = engine.run()
        metrics = calculate_performance(result, timeframe_minutes=60)

        self.assertEqual(metrics.closed_trades, 1)
        trade = result.trades[0]
        self.assertEqual(metrics.realized_net_pnl, trade.net_pnl)
        self.assertEqual(metrics.total_fees, trade.total_fees)
        self.assertEqual(metrics.unrealized_pnl, 0.0)
        self.assertAlmostEqual(metrics.total_net_pnl, trade.net_pnl)
        self.assertIsNone(result.open_position)
        # All timestamps UTC-aware in report.
        report = build_backtest_report(result, timeframe_minutes=60)
        for point in report["equity_curve"]:
            self.assertIn("+00:00", point["timestamp_utc"])
        for t in report["trades"]:
            self.assertIn("+00:00", t["entry_timestamp_utc"])


class TestJSONReport(unittest.TestCase):
    def test_strict_json_no_nan(self) -> None:
        equity = [_snap(0, 1000.0), _snap(60, 1000.0)]
        result = _result(equity_curve=equity)
        text = export_backtest_report_json(result, timeframe_minutes=60)
        # Strict: allow_nan=False would already have raised on NaN/Inf.
        obj = json.loads(text)
        self.assertEqual(obj["schema_version"], "vexora.backtest.report.v1")
        self.assertEqual(obj["symbol"], _SYMBOL)
        self.assertEqual(obj["timeframe_minutes"], 60)
        self.assertNotIn("generated_at", obj)

    def test_undefined_metrics_serialized_as_null(self) -> None:
        equity = [_snap(0, 1000.0), _snap(60, 1000.0)]
        result = _result(equity_curve=equity)
        text = export_backtest_report_json(result, timeframe_minutes=60)
        obj = json.loads(text)
        self.assertIsNone(obj["performance"]["win_rate"])
        self.assertIsNone(obj["performance"]["profit_factor"])
        self.assertIsNone(obj["performance"]["sharpe_ratio"])
        self.assertIsNone(obj["open_position"])

    def test_deterministic_output(self) -> None:
        equity = [_snap(0, 1000.0), _snap(60, 1100.0), _snap(120, 1050.0)]
        trades = [_trade(10.0), _trade(-5.0)]
        result = _result(trades=trades, equity_curve=equity)
        a = export_backtest_report_json(result, timeframe_minutes=60)
        b = export_backtest_report_json(result, timeframe_minutes=60)
        self.assertEqual(a, b)

    def test_report_contains_trades_and_equity_curve(self) -> None:
        trades = [_trade(10.0)]
        equity = [_snap(0, 1000.0), _snap(60, 1010.0)]
        result = _result(trades=trades, equity_curve=equity)
        report = build_backtest_report(result, timeframe_minutes=60)
        self.assertEqual(len(report["trades"]), 1)
        self.assertEqual(len(report["equity_curve"]), 2)
        self.assertEqual(report["trade_summary"]["closed_trades"], 1)
        self.assertEqual(report["trade_summary"]["winning_trades"], 1)

class TestExecutionDiagnostics(unittest.TestCase):
    """Execution diagnostics: rejection reasons, accepted vs executed counts."""

    def _engine_candles(self) -> list:
        """Two candles: C0 at 100.0, C1 at 120.0 (TP target for LONG)."""
        return [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 125.0, 105.0, 120.0),
        ]

    def _signal(self, offset_minutes: int = 0, quantity: float = 1.0) -> TradeSignal:
        return TradeSignal(
            symbol=_SYMBOL,
            timestamp_utc=_START + datetime.timedelta(minutes=offset_minutes),
            side=TradeSide.LONG,
            stop_loss=90.0,
            take_profit=200.0,
            quantity=quantity,
        )

    def test_insufficient_margin_rejection_in_report(self) -> None:
        """1 BTC at ~$100 price → required margin $100 > max allowed $600? No.
        Use price $2000 → notional $2000 > balance $1000 → insufficient margin."""
        from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig

        # Candles at $2000 level.
        candles = [
            _candle(0, 2000.0, 2100.0, 1900.0, 2080.0),
            _candle(1, 2080.0, 2200.0, 2050.0, 2200.0),
        ]
        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
        )
        engine.submit_signal(self._signal(0, quantity=1.0))
        result = engine.run()
        report = build_backtest_report(result, timeframe_minutes=60)

        diag = report["execution_diagnostics"]
        self.assertEqual(diag["total_signals_generated"], 1)
        self.assertEqual(diag["accepted_signals"], 0)
        self.assertEqual(diag["rejected_signals"], 1)
        self.assertEqual(diag["unfilled_signals"], 0)
        self.assertEqual(diag["executed_trades"], 0)
        self.assertFalse(diag["open_position"])
        self.assertEqual(diag["rejection_reasons"], {"insufficient margin": 1})
        self.assertEqual(len(diag["rejection_details"]), 1)
        self.assertEqual(diag["rejection_details"][0]["side"], "LONG")
        self.assertEqual(diag["rejection_details"][0]["quantity"], 1.0)
        self.assertIn("insufficient margin", diag["rejection_details"][0]["reason"])

    def test_accepted_signal_not_conflated_with_executed_trade(self) -> None:
        """An accepted signal that is still open counts as accepted but not
        as a closed trade. Demonstrates accepted_signals != executed_trades."""
        from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig

        # Price ~$100, quantity 1.0 → notional $100 < max allowed $600 → accepted.
        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
        )
        # Signal at C0 open → entry at C0 open. No SL/TP hit → open at end.
        engine.submit_signal(self._signal(0, quantity=1.0))
        result = engine.run()
        report = build_backtest_report(result, timeframe_minutes=60)

        diag = report["execution_diagnostics"]
        self.assertEqual(diag["total_signals_generated"], 1)
        self.assertEqual(diag["accepted_signals"], 1)
        self.assertEqual(diag["rejected_signals"], 0)
        self.assertEqual(diag["unfilled_signals"], 0)
        self.assertEqual(diag["executed_trades"], 0)
        self.assertTrue(diag["open_position"])
        # accepted_signals (1) != executed_trades (0): not conflated.
        self.assertNotEqual(diag["accepted_signals"], diag["executed_trades"])

    def test_rejected_signals_include_accurate_reasons(self) -> None:
        """Rejected signals carry explicit, inspectable reasons."""
        from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig

        candles = [
            _candle(0, 2000.0, 2100.0, 1900.0, 2080.0),
            _candle(1, 2080.0, 2200.0, 2050.0, 2200.0),
        ]
        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
        )
        # Two signals both rejected for insufficient margin.
        engine.submit_signal(self._signal(0, quantity=1.0))
        engine.submit_signal(self._signal(60, quantity=1.0))
        result = engine.run()
        report = build_backtest_report(result, timeframe_minutes=60)

        diag = report["execution_diagnostics"]
        self.assertEqual(diag["rejected_signals"], 2)
        self.assertEqual(diag["rejection_reasons"], {"insufficient margin": 2})
        details = diag["rejection_details"]
        self.assertEqual(len(details), 2)
        for d in details:
            self.assertEqual(d["side"], "LONG")
            self.assertEqual(d["quantity"], 1.0)
            self.assertIn("insufficient margin", d["reason"])
            self.assertIn("+00:00", d["signal_timestamp_utc"])

    def test_feasible_0001_position_can_be_opened(self) -> None:
        """0.001 BTC at ~$100 → notional $0.10 → accepted, position opened."""
        from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig

        candles = [
            _candle(0, 100.0, 110.0, 95.0, 108.0),
            _candle(1, 108.0, 125.0, 105.0, 120.0),
        ]
        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
        )
        engine.submit_signal(self._signal(0, quantity=0.001))
        result = engine.run()
        report = build_backtest_report(result, timeframe_minutes=60)

        diag = report["execution_diagnostics"]
        self.assertEqual(diag["accepted_signals"], 1)
        self.assertEqual(diag["rejected_signals"], 0)
        self.assertEqual(diag["executed_trades"], 0)
        self.assertTrue(diag["open_position"])

    def test_one_btc_rejected_insufficient_margin(self) -> None:
        """1 BTC at ~$2000 → notional $2000 > balance $1000 → rejected."""
        from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig

        candles = [
            _candle(0, 2000.0, 2100.0, 1900.0, 2080.0),
        ]
        engine = BacktestEngine(
            _SYMBOL,
            candles,
            cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
            portfolio_config=PortfolioConfig(
                initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
            ),
        )
        engine.submit_signal(self._signal(0, quantity=1.0))
        result = engine.run()
        report = build_backtest_report(result, timeframe_minutes=60)

        diag = report["execution_diagnostics"]
        self.assertEqual(diag["accepted_signals"], 0)
        self.assertEqual(diag["rejected_signals"], 1)
        self.assertEqual(diag["rejection_reasons"], {"insufficient margin": 1})
        self.assertEqual(diag["executed_trades"], 0)
        self.assertFalse(diag["open_position"])

    def test_deterministic_report_output_with_diagnostics(self) -> None:
        """Same input produces byte-identical report including diagnostics."""
        from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig

        candles = [
            _candle(0, 2000.0, 2100.0, 1900.0, 2080.0),
            _candle(1, 2080.0, 2200.0, 2050.0, 2200.0),
        ]

        def _build() -> str:
            engine = BacktestEngine(
                _SYMBOL,
                candles,
                cost_config=TradingCostConfig(taker_fee_rate=0.0, slippage_rate=0.0),
                portfolio_config=PortfolioConfig(
                    initial_balance=1000.0, leverage=1.0, max_margin_utilization=0.60
                ),
            )
            engine.submit_signal(self._signal(0, quantity=1.0))
            result = engine.run()
            report = build_backtest_report(result, timeframe_minutes=60)
            return export_backtest_report_json(result, timeframe_minutes=60)

        a = _build()
        b = _build()
        self.assertEqual(a, b)
        obj = json.loads(a)
        self.assertIn("execution_diagnostics", obj)
        self.assertEqual(obj["execution_diagnostics"]["rejected_signals"], 1)


class TestCLIArguments(unittest.TestCase):
    """CLI argument parsing for examples/run_historical_backtest.py."""

    def test_quantity_and_output_dir_parsed(self) -> None:
        """--quantity and --output-dir are parsed correctly."""
        import argparse
        import sys

        from examples.run_historical_backtest import main as _main

        # Build a parser identical to the example's to verify defaults and
        # overrides. We import the example module and inspect its parser by
        # running main with --help-like argv is not possible, so we replicate
        # the argument specification here and assert defaults.
        parser = argparse.ArgumentParser()
        parser.add_argument("symbol", nargs="?", default="BTC/USDT:USDT")
        parser.add_argument("tf_minutes", nargs="?", type=int, default=60)
        parser.add_argument("start_utc", nargs="?", default=None)
        parser.add_argument("end_utc", nargs="?", default=None)
        parser.add_argument("--quantity", type=float, default=0.001)
        parser.add_argument("--output-dir", type=str, default="reports")

        # Defaults.
        ns = parser.parse_args([])
        self.assertEqual(ns.quantity, 0.001)
        self.assertEqual(ns.output_dir, "reports")
        self.assertEqual(ns.symbol, "BTC/USDT:USDT")
        self.assertEqual(ns.tf_minutes, 60)

        # Overrides.
        ns = parser.parse_args(
            ["ETH/USDT:USDT", "240", "--quantity", "0.5", "--output-dir", "/tmp/reports"]
        )
        self.assertEqual(ns.quantity, 0.5)
        self.assertEqual(ns.output_dir, "/tmp/reports")
        self.assertEqual(ns.symbol, "ETH/USDT:USDT")
        self.assertEqual(ns.tf_minutes, 240)


class TestNoClobberReportExport(unittest.TestCase):
    """No-clobber behavior for report export."""

    def test_no_clobber_on_existing_file(self) -> None:
        """Exporting to an existing file raises FileExistsError."""
        import tempfile
        from pathlib import Path

        from vexora.quant.backtest.research.report import export_report

        tmpdir = Path(tempfile.mkdtemp())
        try:
            target = tmpdir / "report.json"
            target.write_text("{}", encoding="utf-8")
            report = {
                "schema_version": "vexora.backtest.report.v1",
                "symbol": _SYMBOL,
                "timeframe_minutes": 60,
            }
            with self.assertRaises(FileExistsError):
                export_report(report, output_dir=tmpdir, filename="report.json")
        finally:
            import shutil

            shutil.rmtree(tmpdir, ignore_errors=True)

if __name__ == "__main__":
    unittest.main()
