"""Unit tests for vexora.api.backtest endpoints (Task 1.11).

Tests the FastAPI backend routes using mocked dependencies.
"""

from __future__ import annotations

import datetime
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from vexora.api.routes.runs import router as runs_router
from vexora.api.routes.compare import router as compare_router
from vexora.api.routes.datasets import router as datasets_router
from vexora.api.routes.health import router as health_router
from vexora.api.routes.overview import router as overview_router
from vexora.quant.backtest.research.registry import ResearchRunRecord


def make_app():
    from vexora.api.main import create_app

    return create_app()


def _make_record(run_id: str = "run_1") -> ResearchRunRecord:
    return ResearchRunRecord(
        run_id=run_id,
        run_type="backtest",
        created_at_utc=datetime.datetime(2024, 6, 1, tzinfo=datetime.timezone.utc),
        schema_version=1,
        code_revision=None,
        working_tree_dirty=False,
        ohlcv_dataset_id="ds_1",
        funding_dataset_id=None,
        symbol="BTC/USDT:USDT",
        timeframe_minutes=60,
        strategy_name="SMA Crossover",
        strategy_parameters={"fast_window": 5, "slow_window": 10},
        cost_config={"taker_fee_rate": 0.0004, "slippage_rate": 0.0005},
        portfolio_config={"initial_balance": 1000.0, "leverage": 1.0, "max_margin_utilization": 0.60},
        funding_timing_policy="Second-precision candle boundary matching",
        initial_balance=1000.0,
        final_equity=1050.0,
        total_net_pnl=50.0,
        realized_net_pnl=50.0,
        return_pct=5.0,
        total_fees=1.0,
        funding_pnl=0.0,
        closed_trades=3,
        win_rate=0.67,
        profit_factor=2.0,
        expectancy=16.67,
        max_drawdown=10.0,
        sharpe_ratio=1.5,
        sortino_ratio=2.0,
        num_folds=None,
        profitable_folds=None,
        losing_folds=None,
        avg_fold_return=None,
        median_fold_return=None,
        sum_fold_pnl=None,
        fold_summaries=None,
        report_path="/reports/run_1.json",
        report_sha256="a" * 64,
        report_schema_version="vexora.backtest.report.v1",
    )


class TestHealth(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["version"], "1.0.0")


class TestOverview(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    @patch("vexora.api.routes.overview.get_catalog")
    @patch("vexora.api.routes.overview.get_registry")
    def test_overview_endpoint(self, mock_registry, mock_catalog):
        mock_cat = MagicMock()
        mock_cat.list_datasets.return_value = [
            {
                "symbol": "BTC/USDT:USDT",
                "tf_minutes": 60,
                "row_count": 4416,
                "first_open_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
                "last_open_utc": datetime.datetime(2024, 11, 29, tzinfo=datetime.timezone.utc),
                "created_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
            }
        ]
        mock_cat.list_funding_datasets.return_value = [
            {
                "symbol": "BTC/USDT:USDT",
                "row_count": 552,
                "first_funding_time_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
                "last_funding_time_utc": datetime.datetime(2024, 11, 29, tzinfo=datetime.timezone.utc),
                "created_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
            }
        ]
        mock_catalog.return_value = mock_cat

        mock_reg = MagicMock()
        mock_reg.list_runs.return_value = [_make_record(run_id="run_1")]
        mock_registry.return_value = mock_reg

        response = self.client.get("/api/overview")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["run_count"], 1)
        self.assertEqual(data["ohlcv_dataset_count"], 1)
        self.assertEqual(data["funding_dataset_count"], 1)
        self.assertIsNotNone(data["latest_run"])
        self.assertEqual(data["latest_run"]["run_id"], "run_1")
        self.assertIsNotNone(data["selected_metrics"])


class TestDatasets(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    @patch("vexora.api.routes.datasets.get_catalog")
    def test_datasets_endpoint(self, mock_catalog):
        mock_cat = MagicMock()
        mock_cat.list_datasets.return_value = [
            {
                "dataset_id": "ds_1",
                "symbol": "BTC/USDT:USDT",
                "tf_minutes": 60,
                "row_count": 4416,
                "first_open_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
                "last_open_utc": datetime.datetime(2024, 11, 29, tzinfo=datetime.timezone.utc),
                "created_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
            }
        ]
        mock_cat.list_funding_datasets.return_value = [
            {
                "dataset_id": "fds_1",
                "symbol": "BTC/USDT:USDT",
                "row_count": 552,
                "first_funding_time_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
                "last_funding_time_utc": datetime.datetime(2024, 11, 29, tzinfo=datetime.timezone.utc),
                "created_utc": datetime.datetime(2024, 5, 29, tzinfo=datetime.timezone.utc),
            }
        ]
        mock_catalog.return_value = mock_cat

        response = self.client.get("/api/datasets")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["datasets"]), 2)
        self.assertEqual(data["datasets"][0]["symbol"], "BTC/USDT:USDT")
        self.assertEqual(data["datasets"][1]["data_type"], "funding_rate")


class TestRuns(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    @patch("vexora.api.routes.runs.get_registry")
    def test_runs_endpoint(self, mock_registry):
        mock_reg = MagicMock()
        mock_reg.list_runs.return_value = [_make_record(run_id="run_1")]
        mock_registry.return_value = mock_reg

        response = self.client.get("/api/runs")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(len(data["runs"]), 1)
        self.assertEqual(data["runs"][0]["run_id"], "run_1")
        self.assertEqual(data["runs"][0]["symbol"], "BTC/USDT:USDT")


class TestRunDetail(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    @patch("vexora.api.routes.run_detail.get_registry")
    def test_run_detail_endpoint(self, mock_registry):
        mock_reg = MagicMock()
        mock_record = _make_record(run_id="run_1")
        mock_reg.get_run.return_value = mock_record
        mock_registry.return_value = mock_reg

        response = self.client.get("/api/runs/run_1")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["run_id"], "run_1")
        self.assertEqual(data["symbol"], "BTC/USDT:USDT")
        self.assertEqual(data["strategy_name"], "SMA Crossover")

    @patch("vexora.api.routes.run_detail.get_registry")
    def test_run_detail_not_found(self, mock_registry):
        mock_reg = MagicMock()
        mock_reg.get_run.side_effect = FileNotFoundError("run not found")
        mock_registry.return_value = mock_reg

        response = self.client.get("/api/runs/nonexistent")
        self.assertEqual(response.status_code, 404)


class TestCompare(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    @patch("vexora.api.routes.compare.get_registry")
    def test_compare_endpoint(self, mock_registry):
        from vexora.quant.backtest.research.registry import ExperimentComparison

        mock_reg = MagicMock()
        mock_reg.compare_runs.return_value = ExperimentComparison(
            run_ids=("run_1", "run_2"),
            runs=(
                _make_record(run_id="run_1"),
                _make_record(run_id="run_2"),
            ),
            compatible=True,
            incompatibility_notes=(),
            side_by_side={
                "total_net_pnl": [50.0, -30.0],
                "symbol": ["BTC/USDT:USDT", "BTC/USDT:USDT"],
                "closed_trades": [3, 2],
            },
        )
        mock_registry.return_value = mock_reg

        response = self.client.post("/api/runs/compare", json={"run_ids": ["run_1", "run_2"]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["run_ids"], ["run_1", "run_2"])
        self.assertTrue(data["compatible"])
        self.assertEqual(len(data["runs"]), 2)


class TestBacktest(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    @patch("vexora.api.routes.backtest.get_registry")
    @patch("vexora.api.routes.backtest.get_catalog")
    @patch("vexora.api.routes.backtest.run_historical_backtest")
    @patch("vexora.api.routes.backtest.build_research_report")
    @patch("vexora.api.routes.backtest.export_report")
    def test_backtest_endpoint(
        self, mock_export, mock_build, mock_run, mock_catalog, mock_registry
    ):
        mock_registry_obj = MagicMock()
        mock_registry_obj.register_backtest_run.return_value = MagicMock(run_id="run_new")
        mock_registry.return_value = mock_registry_obj

        mock_catalog_obj = MagicMock()
        mock_catalog_obj.list_datasets.return_value = [{"dataset_id": "ds_1"}]
        mock_catalog_obj.list_funding_datasets.return_value = []
        mock_catalog.return_value = mock_catalog_obj

        # Create a proper result-like mock with all attributes needed
        mock_backtest_result = MagicMock()
        mock_backtest_result.final_equity = 1050.0
        mock_backtest_result.total_fees = 1.0
        mock_backtest_result.total_funding_pnl = 0.0
        mock_backtest_result.trades = []
        mock_backtest_result.open_position = None
        mock_backtest_result.equity_curve = []
        mock_backtest_result.gross_pnl = 50.0
        mock_backtest_result.unrealized_gross_pnl = 0.0
        mock_backtest_result.realized_gross_pnl = 50.0
        mock_backtest_result.total_net_pnl = 50.0
        mock_backtest_result.final_wallet_balance = 1050.0

        mock_perf_metrics = MagicMock()
        mock_perf_metrics.total_net_pnl = 50.0
        mock_perf_metrics.total_return_pct = 5.0
        mock_perf_metrics.total_fees = 1.0
        mock_perf_metrics.total_funding_pnl = 0.0
        mock_perf_metrics.gross_pnl = 50.0
        mock_perf_metrics.unrealized_pnl = 0.0
        mock_perf_metrics.realized_net_pnl = 50.0
        mock_perf_metrics.win_rate = 0.67
        mock_perf_metrics.profit_factor = 2.0
        mock_perf_metrics.expectancy = 16.67
        mock_perf_metrics.max_drawdown_absolute = 10.0
        mock_perf_metrics.max_drawdown_pct = 5.0
        mock_perf_metrics.sharpe_ratio = 1.5
        mock_perf_metrics.sortino_ratio = 2.0
        mock_perf_metrics.closed_trades = 3
        mock_perf_metrics.winning_trades = 2
        mock_perf_metrics.losing_trades = 1

        mock_run.return_value = MagicMock(
            symbol="BTC/USDT:USDT",
            strategy_name="SMA Crossover",
            tf_minutes=60,
            strategy_parameters={"fast_window": 5, "slow_window": 10},
            backtest_result=mock_backtest_result,
            performance_metrics=mock_perf_metrics,
            equity_curve=[],
            report={"schema_version": "vexora.research.report.v1"},
            cost_config={"taker_fee_rate": 0.0004, "slippage_rate": 0.0005},
            portfolio_config={"initial_balance": 1000.0, "leverage": 1.0, "max_margin_utilization": 0.60},
            dataset_id="ds_1",
            funding_dataset_id=None,
            total_net_pnl=50.0,
            entry_price=100.0,
            exit_price=105.0,
            quantity=1.0,
            entry_timestamp_utc="2024-06-01T10:00:00+00:00",
            exit_timestamp_utc="2024-06-01T11:00:00+00:00",
            exit_reason="TAKE_PROFIT",
        )

        mock_export.return_value = "/reports/run_new.json"

        response = self.client.post("/api/runs/backtest", json={
            "symbol": "BTC/USDT:USDT",
            "tf_minutes": 60,
            "dataset_id": "ds_1",
            "strategy_name": "SMA Crossover",
            "quantity": 0.001,
            "stop_loss_pct": 0.05,
            "take_profit_pct": 0.10,
            "fast_window": 5,
            "slow_window": 10,
            "initial_balance": 1000.0,
            "leverage": 1.0,
            "max_margin_utilization": 0.60,
            "taker_fee_rate": 0.0004,
            "slippage_rate": 0.0005,
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["run_id"], "run_new")


if __name__ == "__main__":
    unittest.main()
