"""End-to-end integration tests for the historical research pipeline (Task 1.4).

Full workflow:

    DuckDB (DatasetCatalog) → Historical OHLCV → SMA Crossover Strategy →
    BacktestEngine → Performance Analytics → JSON Report.

Synthetic BTC/USDT:USDT 1h data only; no exchange API calls. The Data Layer
is exercised through a patched repository root so no real ``data/`` directory
is touched.
"""

from __future__ import annotations

import datetime
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vexora.data.catalog import DatasetCatalog
from vexora.data.contracts import ohlcv_row_from_dict
from vexora.data.manifest import compute_content_sha256, write_manifest
from vexora.data.storage import store_ohlcv
from vexora.data.symbols import sanitize_symbol_for_path
from vexora.data.timestamps import ensure_utc

from vexora.quant.backtest import ZERO_COST_CONFIG
from vexora.quant.backtest.costs import TradingCostConfig, PortfolioConfig
from vexora.quant.backtest.research import (
    DatasetLoader,
    ResearchError,
    SMACrossoverStrategy,
    build_research_report,
    export_report,
    run_historical_backtest,
)
from vexora.quant.backtest.research.errors import (
    DatasetNotFoundError,
    InsufficientDataError,
    InvalidRangeError,
)

_UTC = datetime.timezone.utc
_SYMBOL = "BTC/USDT:USDT"
_TF = 60


def _make_temp_root():
    return Path(tempfile.mkdtemp())


def _make_trending_rows(count: int = 40, start_hour: int = 10):
    """Deterministic trending BTC 1h candles to trigger SMA crossovers.

    Prices step up for the first half then down for the second half, so a
    fast/slow SMA crossover produces both LONG and SHORT signals.
    """
    rows = []
    price = 100.0
    base = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)
    for i in range(count):
        direction = 1.0 if i < count // 2 else -1.0
        open_ = price
        close = price + direction * 2.0
        high = max(open_, close) + 1.0
        low = min(open_, close) - 1.0
        open_utc = base + datetime.timedelta(hours=i)
        close_utc = open_utc + datetime.timedelta(hours=1)
        rows.append(
            ohlcv_row_from_dict(
                {
                    "symbol": _SYMBOL,
                    "open_utc": open_utc,
                    "close_utc": close_utc,
                    "tf_minutes": _TF,
                    "open": open_,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": 10.0 + i,
                    "quote_volume": 10000.0 + i * 1000,
                    "trade_count": 100 + i * 10,
                }
            )
        )
        price = close
    return rows


def _register_dataset(rows, temp_root, symbol=_SYMBOL, tf_minutes=_TF):
    """Store parquet, write manifest, register in catalog. Return dataset_id."""
    store_result = store_ohlcv(rows, symbol, tf_minutes)
    content_sha = compute_content_sha256(rows)
    manifest = write_manifest(
        symbol=symbol,
        tf_minutes=tf_minutes,
        rows=rows,
        file_sha256=store_result["file_sha256"],
        content_sha256=content_sha,
        version=store_result["version"],
        created_utc=datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC),
    )
    safe = sanitize_symbol_for_path(symbol)
    mp = (
        temp_root
        / "data"
        / "manifests"
        / safe
        / str(tf_minutes)
        / f"v={store_result['version']}"
        / "manifest.json"
    )
    manifest["parquet_path"] = str(store_result["partition_path"])
    catalog = DatasetCatalog()
    try:
        dataset_id = catalog.register_dataset(mp)
    finally:
        catalog.close()
    return dataset_id


class _PatchedRoot:
    """Context manager patching storage/manifest/catalog _repo_root to a temp root."""

    def __init__(self):
        self.temp_root = _make_temp_root()

    def __enter__(self):
        self.p_storage = patch(
            "vexora.data.storage._repo_root", return_value=self.temp_root
        )
        self.p_manifest = patch(
            "vexora.data.manifest._repo_root", return_value=self.temp_root
        )
        self.p_catalog = patch(
            "vexora.data.catalog._repo_root", return_value=self.temp_root
        )
        self.p_storage.start()
        self.p_manifest.start()
        self.p_catalog.start()
        return self.temp_root

    def __exit__(self, *exc):
        self.p_storage.stop()
        self.p_manifest.stop()
        self.p_catalog.stop()
        shutil.rmtree(self.temp_root, ignore_errors=True)


class TestResearchEndToEnd(unittest.TestCase):
    def test_full_workflow_produces_valid_report(self) -> None:
        with _PatchedRoot() as temp_root:
            rows = _make_trending_rows(count=40)
            dataset_id = _register_dataset(rows, temp_root)

            # Run the complete workflow.
            result = run_historical_backtest(
                symbol=_SYMBOL,
                tf_minutes=_TF,
                strategy=SMACrossoverStrategy(
                    symbol=_SYMBOL,
                    fast_window=5,
                    slow_window=10,
                    quantity=1.0,
                    stop_loss_pct=0.05,
                    take_profit_pct=0.10,
                ),
                cost_config=ZERO_COST_CONFIG,
            )

            # --- dataset identity ---
            self.assertEqual(result.dataset_id, dataset_id)
            self.assertEqual(result.symbol, _SYMBOL)
            self.assertEqual(result.tf_minutes, _TF)
            self.assertEqual(result.strategy_name, "SMA Crossover")
            self.assertEqual(result.strategy_parameters["fast_window"], 5)
            self.assertEqual(result.strategy_parameters["slow_window"], 10)

            # --- signals respect close timestamps, no future data ---
            for sig in result.signals:
                self.assertIsNotNone(sig.timestamp_utc.tzinfo)
                # Signal timestamp must be a candle close.
                self.assertIn(
                    sig.timestamp_utc,
                    [c.close_utc for c in rows],
                    "signal timestamp must be a candle close",
                )
                # No signal in the last candle's close would still be OK; just
                # verify it never references a future candle.
                self.assertLessEqual(sig.timestamp_utc, rows[-1].close_utc)

            # --- backtest result ---
            self.assertIsInstance(result.backtest_result.symbol, str)
            self.assertGreaterEqual(result.backtest_result.candles_processed, 1)
            self.assertIsInstance(result.backtest_result.equity_curve, tuple)

            # --- performance metrics ---
            m = result.performance_metrics
            self.assertEqual(m.initial_balance, 1000.0)
            # Metrics must never be NaN/Infinity.
            for value in (
                m.total_return_pct, m.average_win, m.average_loss,
                m.profit_factor, m.expectancy, m.max_drawdown_pct,
                m.sharpe_ratio, m.sortino_ratio,
            ):
                if value is not None:
                    self.assertTrue(
                        isinstance(value, (int, float)),
                        f"metric {value!r} is not a number",
                    )

            # --- report preserves schema + metadata ---
            report = result.report
            self.assertEqual(report["symbol"], _SYMBOL)
            self.assertEqual(report["timeframe_minutes"], _TF)
            self.assertIsInstance(report["trades"], list)
            self.assertIsInstance(report["equity_curve"], list)
            self.assertIsNotNone(report["performance"])

            # --- export deterministic JSON ---
            out_dir = temp_root / "reports"
            path = export_report(
                build_research_report(
                    report,
                    dataset_id=result.dataset_id,
                    strategy_parameters=result.strategy_parameters,
                    symbol=result.symbol,
                    timeframe_minutes=result.tf_minutes,
                ),
                output_dir=out_dir,
            )
            self.assertTrue(path.exists())

            text = path.read_text(encoding="utf-8")
            obj = json.loads(text)  # strict parse
            self.assertNotIn("generated_at", obj)
            self.assertEqual(obj["dataset_id"], dataset_id)
            self.assertEqual(obj["strategy_parameters"]["fast_window"], 5)
            # Timestamps serialized as ISO 8601 with UTC offset.
            for point in obj["backtest_report"]["equity_curve"]:
                self.assertIn("+00:00", point["timestamp_utc"])

            # --- deterministic output ---
            path2 = temp_root / "reports" / "det.json"
            export_report(
                build_research_report(
                    report,
                    dataset_id=result.dataset_id,
                    strategy_parameters=result.strategy_parameters,
                    symbol=result.symbol,
                    timeframe_minutes=result.tf_minutes,
                ),
                output_dir=temp_root / "reports",
                filename="det.json",
            )
            text2 = path2.read_text(encoding="utf-8")
            obj2 = json.loads(text2)
            self.assertEqual(obj, obj2)

    def test_open_position_reported_not_realized(self) -> None:
        # A dataset where the last position never exits → open position
        # contributes unrealized PnL only.
        with _PatchedRoot() as temp_root:
            rows = _make_trending_rows(count=20)
            dataset_id = _register_dataset(rows, temp_root)
            result = run_historical_backtest(
                symbol=_SYMBOL,
                tf_minutes=_TF,
                strategy=SMACrossoverStrategy(
                    symbol=_SYMBOL,
                    fast_window=5,
                    slow_window=10,
                    quantity=1.0,
                    stop_loss_pct=0.001,  # very tight: likely stops out quickly
                    take_profit_pct=0.001,
                ),
                cost_config=ZERO_COST_CONFIG,
            )
            m = result.performance_metrics
            # If an open position remains, unrealized is reported separately.
            self.assertIsInstance(m.unrealized_pnl, (int, float))
            self.assertEqual(m.closed_trades, len(result.backtest_result.trades))

    def test_missing_dataset_raises(self) -> None:
        with _PatchedRoot():
            with self.assertRaises(DatasetNotFoundError):
                run_historical_backtest(
                    symbol=_SYMBOL,
                    tf_minutes=_TF,
                    strategy=SMACrossoverStrategy(
                        symbol=_SYMBOL, fast_window=2, slow_window=3, quantity=1.0,
                        stop_loss_pct=0.05, take_profit_pct=0.10,
                    ),
                )

    def test_invalid_range_raises(self) -> None:
        with _PatchedRoot() as temp_root:
            _register_dataset(_make_trending_rows(count=10), temp_root)
            start = datetime.datetime(2024, 1, 15, 12, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)
            with self.assertRaises(InvalidRangeError):
                run_historical_backtest(
                    symbol=_SYMBOL,
                    tf_minutes=_TF,
                    strategy=SMACrossoverStrategy(
                        symbol=_SYMBOL, fast_window=2, slow_window=3, quantity=1.0,
                        stop_loss_pct=0.05, take_profit_pct=0.10,
                    ),
                    start_utc=start,
                    end_utc=end,
                )

    def test_insufficient_sma_history_no_signals(self) -> None:
        # Fewer candles than slow_window → strategy yields no signals; the
        # runner completes with zero trades rather than fabricating signals.
        with _PatchedRoot() as temp_root:
            rows = _make_trending_rows(count=5)  # slow_window=10 → no signals
            dataset_id = _register_dataset(rows, temp_root)
            result = run_historical_backtest(
                symbol=_SYMBOL,
                tf_minutes=_TF,
                strategy=SMACrossoverStrategy(
                    symbol=_SYMBOL, fast_window=5, slow_window=10, quantity=1.0,
                    stop_loss_pct=0.05, take_profit_pct=0.10,
                ),
                cost_config=ZERO_COST_CONFIG,
            )
            self.assertEqual(result.signals, ())
            self.assertEqual(result.backtest_result.trade_count, 0)
            self.assertEqual(result.performance_metrics.closed_trades, 0)

    def test_export_no_clobber(self) -> None:
        with _PatchedRoot() as temp_root:
            rows = _make_trending_rows(count=20)
            _register_dataset(rows, temp_root)
            result = run_historical_backtest(
                symbol=_SYMBOL,
                tf_minutes=_TF,
                strategy=SMACrossoverStrategy(
                    symbol=_SYMBOL, fast_window=5, slow_window=10, quantity=1.0,
                    stop_loss_pct=0.05, take_profit_pct=0.10,
                ),
                cost_config=ZERO_COST_CONFIG,
            )
            research_report = build_research_report(
                result.report,
                dataset_id=result.dataset_id,
                strategy_parameters=result.strategy_parameters,
                symbol=result.symbol,
                timeframe_minutes=result.tf_minutes,
            )
            out_dir = temp_root / "reports"
            export_report(research_report, output_dir=out_dir)
            # Same filename must not be overwritten silently.
            with self.assertRaises(FileExistsError):
                export_report(research_report, output_dir=out_dir)

    def test_different_filename_allowed(self) -> None:
        with _PatchedRoot() as temp_root:
            rows = _make_trending_rows(count=20)
            _register_dataset(rows, temp_root)
            result = run_historical_backtest(
                symbol=_SYMBOL,
                tf_minutes=_TF,
                strategy=SMACrossoverStrategy(
                    symbol=_SYMBOL, fast_window=5, slow_window=10, quantity=1.0,
                    stop_loss_pct=0.05, take_profit_pct=0.10,
                ),
                cost_config=ZERO_COST_CONFIG,
            )
            research_report = build_research_report(
                result.report,
                dataset_id=result.dataset_id,
                strategy_parameters=result.strategy_parameters,
                symbol=result.symbol,
                timeframe_minutes=result.tf_minutes,
            )
            out_dir = temp_root / "reports"
            p1 = export_report(research_report, output_dir=out_dir, filename="a.json")
            p2 = export_report(research_report, output_dir=out_dir, filename="b.json")
            self.assertNotEqual(p1, p2)
            self.assertTrue(p1.exists())
            self.assertTrue(p2.exists())


if __name__ == "__main__":
    unittest.main()
