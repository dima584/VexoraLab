"""Unit tests for vexora.quant.backtest.research.registry (Task 1.10).

All tests use an on-disk DuckDB registry in a temporary directory.
No external dependencies required.
"""

from __future__ import annotations

import datetime
import hashlib
import pathlib
import shutil
import tempfile
import unittest

from vexora.quant.backtest.research.registry import (
    ExperimentComparison,
    InvalidReportPathError,
    InvalidRunError,
    DuplicateRunError,
    IncompatibleRunError,
    RegistryError,
    ResearchRunRecord,
    ResearchRunRegistry,
    RunNotFoundError,
    compare_runs,
    get_run,
    list_runs,
    register_backtest_run,
    register_walk_forward_run,
)

_UTC = datetime.timezone.utc


def _make_record(
    *,
    run_id: str = "test_run_001",
    run_type: str = "backtest",
    symbol: str = "BTC/USDT:USDT",
    tf_minutes: int = 60,
    initial_balance: float = 1000.0,
    final_equity: float = 1050.0,
    total_net_pnl: float = 50.0,
    total_fees: float = 1.0,
    funding_pnl: float = 0.0,
    closed_trades: int = 5,
    max_drawdown: float = 20.0,
    temp_dir: pathlib.Path | None = None,
    **kwargs,
) -> ResearchRunRecord:
    """Create a ResearchRunRecord with sensible defaults.

    If ``temp_dir`` is provided, a report file is created there and the
    record's ``report_path`` points to it.
    """
    defaults = {
        "run_id": run_id,
        "run_type": run_type,
        "created_at_utc": datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC),
        "schema_version": 1,
        "code_revision": "abc123",
        "working_tree_dirty": False,
        "ohlcv_dataset_id": "ds_abc123",
        "funding_dataset_id": None,
        "symbol": symbol,
        "timeframe_minutes": tf_minutes,
        "strategy_name": "SMA Crossover",
        "strategy_parameters": {"fast_window": 5, "slow_window": 10},
        "cost_config": {"taker_fee_rate": 0.0004, "slippage_rate": 0.0005},
        "portfolio_config": {
            "initial_balance": initial_balance,
            "leverage": 1.0,
            "max_margin_utilization": 0.60,
        },
        "funding_timing_policy": "Second-precision candle boundary matching",
        "initial_balance": initial_balance,
        "final_equity": final_equity,
        "total_net_pnl": total_net_pnl,
        "realized_net_pnl": total_net_pnl,
        "return_pct": total_net_pnl / initial_balance * 100.0,
        "total_fees": total_fees,
        "funding_pnl": funding_pnl,
        "closed_trades": closed_trades,
        "win_rate": 0.6,
        "profit_factor": 1.5,
        "expectancy": total_net_pnl / closed_trades if closed_trades else None,
        "max_drawdown": max_drawdown,
        "sharpe_ratio": 1.2,
        "sortino_ratio": 1.5,
        "num_folds": None,
        "profitable_folds": None,
        "losing_folds": None,
        "avg_fold_return": None,
        "median_fold_return": None,
        "sum_fold_pnl": None,
        "fold_summaries": None,
        "report_path": str(temp_dir / f"{run_id}.json") if temp_dir else "/tmp/report.json",
        "report_sha256": "a" * 64,
        "report_schema_version": "vexora.backtest.report.v1",
    }
    defaults.update(kwargs)
    record = ResearchRunRecord(**defaults)
    if temp_dir:
        report_path = temp_dir / f"{run_id}.json"
        report_path.write_text("{}")
        record = record.__class__(
            **{**record.__dict__, "report_path": str(report_path)}
        )
    return record


class TestResearchRunRegistryInit(unittest.TestCase):
    """Tests for registry database initialization and schema versioning."""

    def setUp(self) -> None:
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_registry_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_registry_creates_database(self) -> None:
        """Registry creates the DuckDB database file on first access."""
        reg = ResearchRunRegistry(db_path=self.db_path)
        _ = reg.con
        reg.close()
        self.assertTrue(self.db_path.exists())

    def test_schema_version_recorded(self) -> None:
        """Schema version is recorded in registry_meta table."""
        reg = ResearchRunRegistry(db_path=self.db_path)
        row = reg.con.execute(
            "SELECT value FROM registry_meta WHERE key = 'schema_version'"
        ).fetchone()
        reg.close()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "1")

    def test_empty_registry_returns_no_runs(self) -> None:
        """Empty registry returns empty list."""
        reg = ResearchRunRegistry(db_path=self.db_path)
        runs = reg.list_runs()
        reg.close()
        self.assertEqual(runs, [])


class TestRegisterBacktestRun(unittest.TestCase):
    """Tests for registering backtest runs."""

    def setUp(self) -> None:
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_registry_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"
        self.reg = ResearchRunRegistry(db_path=self.db_path)

    def tearDown(self) -> None:
        self.reg.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_register_backtest_run(self) -> None:
        """Registering a backtest run creates a retrievable record."""
        record = _make_record(run_type="backtest", temp_dir=self.temp_dir)
        reg_record = self.reg.register_backtest_run(
            result=record,  # type: ignore[arg-type]
            report_path=record.report_path,
        )
        self.assertEqual(reg_record.run_id, record.run_id)
        self.assertEqual(reg_record.run_type, "backtest")
        self.assertEqual(reg_record.symbol, record.symbol)
        self.assertEqual(reg_record.total_net_pnl, record.total_net_pnl)

    def test_register_backtest_run_creates_report_hash(self) -> None:
        """Report SHA-256 is computed from actual file bytes."""
        report_path = self.temp_dir / "test_report.json"
        report_path.write_text('{"schema_version": "test"}', encoding="utf-8")

        record = _make_record(report_path=str(report_path), temp_dir=self.temp_dir)
        reg_record = self.reg.register_backtest_run(
            result=record,  # type: ignore[arg-type]
            report_path=report_path,
        )
        expected_sha = hashlib.sha256(report_path.read_bytes()).hexdigest()
        self.assertEqual(reg_record.report_sha256, expected_sha)

    def test_register_backtest_run_missing_report(self) -> None:
        """Registering with a missing report file raises InvalidReportPathError."""
        # Create a record WITHOUT temp_dir so report_path is /tmp/nonexistent_report.json
        record = _make_record(report_path="/tmp/nonexistent_report.json")
        with self.assertRaises(InvalidReportPathError):
            self.reg.register_backtest_run(
                result=record,  # type: ignore[arg-type]
                report_path=record.report_path,
            )

    def test_register_backtest_run_duplicate_id(self) -> None:
        """Registering the same run_id twice raises DuplicateRunError."""
        record = _make_record(run_id="dup_run", temp_dir=self.temp_dir)
        self.reg.register_backtest_run(
            result=record,  # type: ignore[arg-type]
            report_path=record.report_path,
        )
        with self.assertRaises(DuplicateRunError):
            self.reg.register_backtest_run(
                result=record,  # type: ignore[arg-type]
                report_path=record.report_path,
            )


class TestRegisterWalkForwardRun(unittest.TestCase):
    """Tests for registering walk-forward runs."""

    def setUp(self) -> None:
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_registry_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"
        self.reg = ResearchRunRegistry(db_path=self.db_path)

    def tearDown(self) -> None:
        self.reg.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_register_walk_forward_run(self) -> None:
        """Registering a walk-forward run creates a retrievable record."""
        record = _make_record(
            run_type="walk_forward",
            num_folds=4,
            profitable_folds=1,
            losing_folds=3,
            avg_fold_return=-0.57,
            median_fold_return=-0.19,
            sum_fold_pnl=-22.99,
            temp_dir=self.temp_dir,
        )
        reg_record = self.reg.register_walk_forward_run(
            result=record,  # type: ignore[arg-type]
            report_path=record.report_path,
        )
        self.assertEqual(reg_record.run_type, "walk_forward")
        self.assertEqual(reg_record.num_folds, 4)
        self.assertEqual(reg_record.profitable_folds, 1)
        self.assertEqual(reg_record.losing_folds, 3)


class TestGetRun(unittest.TestCase):
    """Tests for retrieving runs by ID."""

    def setUp(self) -> None:
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_registry_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"
        self.reg = ResearchRunRegistry(db_path=self.db_path)

    def tearDown(self) -> None:
        self.reg.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_get_run_by_id(self) -> None:
        """Retrieving a run by ID returns the correct record."""
        record = _make_record(run_id="get_test_001", temp_dir=self.temp_dir)
        self.reg.register_backtest_run(
            result=record,  # type: ignore[arg-type]
            report_path=record.report_path,
        )
        retrieved = self.reg.get_run("get_test_001")
        self.assertEqual(retrieved.run_id, "get_test_001")
        self.assertEqual(retrieved.symbol, "BTC/USDT:USDT")
        self.assertEqual(retrieved.total_net_pnl, 50.0)

    def test_get_run_not_found(self) -> None:
        """Retrieving a non-existent run raises RunNotFoundError."""
        with self.assertRaises(RunNotFoundError):
            self.reg.get_run("nonexistent_run")


class TestListRuns(unittest.TestCase):
    """Tests for listing runs with filtering."""

    def setUp(self) -> None:
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_registry_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"
        self.reg = ResearchRunRegistry(db_path=self.db_path)

        for i, (sym, tf, rtype, pnl) in enumerate([
            ("BTC/USDT:USDT", 60, "backtest", 50.0),
            ("BTC/USDT:USDT", 60, "walk_forward", -20.0),
            ("ETH/USDT:USDT", 60, "backtest", 100.0),
            ("BTC/USDT:USDT", 240, "backtest", -30.0),
        ]):
            rec = _make_record(
                run_id=f"list_test_{i:03d}",
                symbol=sym,
                tf_minutes=tf,
                run_type=rtype,
                total_net_pnl=pnl,
                temp_dir=self.temp_dir,
            )
            self.reg.register_backtest_run(
                result=rec,  # type: ignore[arg-type]
                report_path=rec.report_path,
            )

    def tearDown(self) -> None:
        self.reg.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_list_all_runs(self) -> None:
        """Listing without filters returns all runs."""
        runs = self.reg.list_runs()
        self.assertEqual(len(runs), 4)

    def test_list_filter_by_run_type(self) -> None:
        """Filtering by run_type returns only matching runs."""
        runs = self.reg.list_runs(run_type="backtest")
        self.assertEqual(len(runs), 3)
        for r in runs:
            self.assertEqual(r.run_type, "backtest")

    def test_list_filter_by_symbol(self) -> None:
        """Filtering by symbol returns only matching runs."""
        runs = self.reg.list_runs(symbol="ETH/USDT:USDT")
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].symbol, "ETH/USDT:USDT")

    def test_list_filter_by_timeframe(self) -> None:
        """Filtering by timeframe returns only matching runs."""
        runs = self.reg.list_runs(timeframe_minutes=240)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0].timeframe_minutes, 240)

    def test_list_filter_by_dataset(self) -> None:
        """Filtering by ohlcv_dataset_id works."""
        runs = self.reg.list_runs(ohlcv_dataset_id="ds_abc123")
        self.assertEqual(len(runs), 4)

    def test_list_chronological_order(self) -> None:
        """Runs are returned in chronological order."""
        runs = self.reg.list_runs()
        for i in range(len(runs) - 1):
            self.assertLessEqual(runs[i].created_at_utc, runs[i + 1].created_at_utc)

    def test_list_pagination(self) -> None:
        """Limit and offset work for pagination."""
        first_page = self.reg.list_runs(limit=2, offset=0)
        second_page = self.reg.list_runs(limit=2, offset=2)
        self.assertEqual(len(first_page), 2)
        self.assertEqual(len(second_page), 2)
        self.assertNotEqual(first_page[0].run_id, second_page[0].run_id)


class TestExperimentComparison(unittest.TestCase):
    """Tests for comparing research runs."""

    def setUp(self) -> None:
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_registry_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"
        self.reg = ResearchRunRegistry(db_path=self.db_path)

    def tearDown(self) -> None:
        self.reg.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_compare_compatible_runs(self) -> None:
        """Comparing runs with same symbol/timeframe/strategy is compatible."""
        r1 = _make_record(run_id="comp_1", symbol="BTC/USDT:USDT", tf_minutes=60,
                         strategy_name="SMA Crossover",
                         strategy_parameters={"fast_window": 5, "slow_window": 10},
                         temp_dir=self.temp_dir)
        r2 = _make_record(run_id="comp_2", symbol="BTC/USDT:USDT", tf_minutes=60,
                         strategy_name="SMA Crossover",
                         strategy_parameters={"fast_window": 5, "slow_window": 10},
                         temp_dir=self.temp_dir)
        self.reg.register_backtest_run(result=r1, report_path=r1.report_path)  # type: ignore[arg-type]
        self.reg.register_backtest_run(result=r2, report_path=r2.report_path)  # type: ignore[arg-type]

        comp = self.reg.compare_runs(("comp_1", "comp_2"))
        self.assertTrue(comp.compatible)
        self.assertEqual(len(comp.incompatibility_notes), 0)

    def test_compare_incompatible_runs(self) -> None:
        """Comparing runs with different symbols is incompatible."""
        r1 = _make_record(run_id="comp_1", symbol="BTC/USDT:USDT",
                         strategy_name="SMA Crossover",
                         strategy_parameters={"fast_window": 5, "slow_window": 10},
                         temp_dir=self.temp_dir)
        r2 = _make_record(run_id="comp_2", symbol="ETH/USDT:USDT",
                         strategy_name="SMA Crossover",
                         strategy_parameters={"fast_window": 5, "slow_window": 10},
                         temp_dir=self.temp_dir)
        self.reg.register_backtest_run(result=r1, report_path=r1.report_path)  # type: ignore[arg-type]
        self.reg.register_backtest_run(result=r2, report_path=r2.report_path)  # type: ignore[arg-type]

        comp = self.reg.compare_runs(("comp_1", "comp_2"))
        self.assertFalse(comp.compatible)
        self.assertGreater(len(comp.incompatibility_notes), 0)

    def test_compare_side_by_side(self) -> None:
        """Side-by-side comparison contains aligned metric values."""
        r1 = _make_record(run_id="comp_1", total_net_pnl=50.0,
                         temp_dir=self.temp_dir)
        r2 = _make_record(run_id="comp_2", total_net_pnl=-30.0,
                         temp_dir=self.temp_dir)
        self.reg.register_backtest_run(result=r1, report_path=r1.report_path)  # type: ignore[arg-type]
        self.reg.register_backtest_run(result=r2, report_path=r2.report_path)  # type: ignore[arg-type]

        comp = self.reg.compare_runs(("comp_1", "comp_2"))
        self.assertEqual(comp.side_by_side["total_net_pnl"], [50.0, -30.0])
        self.assertEqual(comp.side_by_side["symbol"], ["BTC/USDT:USDT", "BTC/USDT:USDT"])


class TestModuleLevelFunctions(unittest.TestCase):
    """Tests for module-level convenience functions."""

    def setUp(self) -> None:
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_registry_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_module_level_register_get_list(self) -> None:
        """Module-level functions work with a custom registry."""
        reg = ResearchRunRegistry(db_path=self.db_path)
        record = _make_record(run_id="mod_test_001", temp_dir=self.temp_dir)
        reg.register_backtest_run(result=record, report_path=record.report_path)  # type: ignore[arg-type]

        retrieved = get_run("mod_test_001", registry=reg)
        self.assertEqual(retrieved.run_id, "mod_test_001")

        runs = list_runs(registry=reg)
        self.assertEqual(len(runs), 1)

        # Comparison needs at least 2 runs, so register another one
        record2 = _make_record(run_id="mod_test_002", temp_dir=self.temp_dir)
        reg.register_backtest_run(result=record2, report_path=record2.report_path)  # type: ignore[arg-type]
        comp = compare_runs(("mod_test_001", "mod_test_002"), registry=reg)
        self.assertEqual(len(comp.runs), 2)

        reg.close()


if __name__ == "__main__":
    unittest.main()
