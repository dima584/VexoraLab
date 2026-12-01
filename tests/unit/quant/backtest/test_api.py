"""Unit tests for vexora.api.backtest endpoints (Task 1.11).

Tests the FastAPI backend routes using mocked dependencies.
"""

from __future__ import annotations

import datetime
import dataclasses
import hashlib
import json
import pathlib
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from vexora.api.comparison import assess_comparison, load_max_drawdown_pct
from vexora.api.routes.runs import router as runs_router
from vexora.api.routes.compare import router as compare_router
from vexora.api.routes.datasets import router as datasets_router
from vexora.api.routes.health import router as health_router
from vexora.api.routes.overview import router as overview_router
from vexora.api.schemas import Comparability
from vexora.quant.backtest.research.registry import (
    ExperimentComparison,
    ResearchRunRecord,
    ResearchRunRegistry,
)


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


def _write_report(
    temp_dir: pathlib.Path,
    run_id: str,
    *,
    max_drawdown_pct: float = 5.0,
    raw_text: str | None = None,
) -> tuple[str, str]:
    """Write a research report file and return (path, sha256)."""
    path = temp_dir / f"{run_id}.json"
    if raw_text is not None:
        path.write_text(raw_text, encoding="utf-8")
    else:
        payload = {
            "schema_version": "vexora.research.report.v1",
            "backtest_report": {
                "performance": {"max_drawdown_pct": max_drawdown_pct}
            },
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return str(path), digest


def _register(
    registry: ResearchRunRegistry,
    temp_dir: pathlib.Path,
    run_id: str,
    *,
    max_drawdown_pct: float = 5.0,
    raw_text: str | None = None,
    **kwargs,
) -> ResearchRunRecord:
    """Register a prebuilt record backed by a real report file."""
    path, digest = _write_report(
        temp_dir, run_id, max_drawdown_pct=max_drawdown_pct, raw_text=raw_text
    )
    record = dataclasses.replace(
        _make_record(run_id),
        report_path=path,
        report_sha256=digest,
        **kwargs,
    )
    registry.register_backtest_run(result=record, report_path=record.report_path)
    return record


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
        # Additive fields present.
        self.assertEqual(data["comparison_class"], "comparable")
        self.assertEqual(len(data["metric_comparability"]), 14)
        self.assertIsInstance(data["warnings"], list)
        self.assertEqual(data["differences"], [])


class TestCompareValidation(unittest.TestCase):
    """Request validation: counts, duplicates, unknown IDs, ordering."""

    def setUp(self):
        self.app = make_app()
        self.client = TestClient(self.app)

    def test_empty_selection_rejected(self):
        response = self.client.post("/api/runs/compare", json={"run_ids": []})
        self.assertEqual(response.status_code, 422)

    def test_single_run_rejected(self):
        response = self.client.post("/api/runs/compare", json={"run_ids": ["a"]})
        self.assertEqual(response.status_code, 422)

    def test_too_many_runs_rejected(self):
        ids = [f"run_{i}" for i in range(11)]
        response = self.client.post("/api/runs/compare", json={"run_ids": ids})
        self.assertEqual(response.status_code, 422)

    def test_duplicate_ids_rejected(self):
        response = self.client.post(
            "/api/runs/compare", json={"run_ids": ["a", "b", "a"]}
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("unique", response.json()["detail"][0]["msg"].lower())

    @patch("vexora.api.routes.compare.get_registry")
    def test_nonexistent_id_returns_404(self, mock_registry):
        from vexora.quant.backtest.research.registry import RunNotFoundError

        mock_reg = MagicMock()
        mock_reg.compare_runs.side_effect = RunNotFoundError("missing")
        mock_registry.return_value = mock_reg

        response = self.client.post(
            "/api/runs/compare", json={"run_ids": ["nope", "nope2"]}
        )
        self.assertEqual(response.status_code, 404)
        body = response.json()
        self.assertEqual(body["error"], "not_found")
        self.assertNotIn("traceback", json.dumps(body).lower())

    @patch("vexora.api.routes.compare.get_registry")
    def test_stable_ordering_preserved(self, mock_registry):
        records = (
            _make_record(run_id="run_3"),
            _make_record(run_id="run_1"),
            _make_record(run_id="run_2"),
        )
        mock_reg = MagicMock()
        mock_reg.compare_runs.return_value = ExperimentComparison(
            run_ids=("run_3", "run_1", "run_2"),
            runs=records,
            compatible=True,
            incompatibility_notes=(),
            side_by_side={},
        )
        mock_registry.return_value = mock_reg

        response = self.client.post(
            "/api/runs/compare",
            json={"run_ids": ["run_3", "run_1", "run_2"]},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["run_ids"], ["run_3", "run_1", "run_2"])
        self.assertEqual(
            [r["run_id"] for r in data["runs"]], ["run_3", "run_1", "run_2"]
        )


class _RealRegistryCompareBase(unittest.TestCase):
    """Base for compare tests backed by a real temporary DuckDB registry."""

    def setUp(self):
        self.temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_cmp_"))
        self.db_path = self.temp_dir / "research_runs.duckdb"
        self.registry = ResearchRunRegistry(db_path=self.db_path)
        self.app = make_app()
        self.client = TestClient(self.app)

    def tearDown(self):
        self.registry.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _post(self, run_ids):
        with patch(
            "vexora.api.routes.compare.get_registry", return_value=self.registry
        ):
            return self.client.post(
                "/api/runs/compare", json={"run_ids": list(run_ids)}
            )


class TestCompareClassification(_RealRegistryCompareBase):
    """Metric-level and overall comparability classification."""

    def test_two_compatible_backtests(self):
        _register(self.registry, self.temp_dir, "a")
        _register(self.registry, self.temp_dir, "b")
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "comparable")
        self.assertTrue(data["compatible"])
        for entry in data["metric_comparability"]:
            self.assertEqual(entry["comparability"], "comparable")

    def test_aggregate_portfolio_config_difference_not_silently_comparable(self):
        # Differ only in an extra portfolio_config key so the aggregate dict
        # differs while every scalar child stays equal.
        _register(
            self.registry, self.temp_dir, "a",
            portfolio_config={"initial_balance": 1000.0, "leverage": 1.0,
                              "max_margin_utilization": 0.6, "mode": "a"},
        )
        _register(
            self.registry, self.temp_dir, "b",
            portfolio_config={"initial_balance": 1000.0, "leverage": 1.0,
                              "max_margin_utilization": 0.6, "mode": "b"},
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")
        dims = {d["dimension"] for d in data["differences"]}
        self.assertIn("portfolio_config", dims)
        by_key = {e["key"]: e for e in data["metric_comparability"]}
        self.assertEqual(
            by_key["total_net_pnl"]["comparability"], "not_comparable"
        )
        self.assertEqual(
            by_key["final_equity"]["comparability"], "not_comparable"
        )

    def test_aggregate_cost_config_difference_not_silently_comparable(self):
        # Differ only in an extra cost_config key so the aggregate dict differs
        # while taker_fee_rate / slippage_rate stay equal.
        _register(
            self.registry, self.temp_dir, "a",
            cost_config={"taker_fee_rate": 0.0004, "slippage_rate": 0.0005,
                         "model": "x"},
        )
        _register(
            self.registry, self.temp_dir, "b",
            cost_config={"taker_fee_rate": 0.0004, "slippage_rate": 0.0005,
                         "model": "y"},
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")
        dims = {d["dimension"] for d in data["differences"]}
        self.assertIn("cost_config", dims)
        by_key = {e["key"]: e for e in data["metric_comparability"]}
        self.assertEqual(
            by_key["total_fees"]["comparability"], "not_comparable"
        )
        self.assertEqual(
            by_key["total_net_pnl"]["comparability"], "not_comparable"
        )

    def test_initial_balance_comparable_under_fundamental_difference(self):
        _register(self.registry, self.temp_dir, "a", symbol="BTC/USDT:USDT")
        _register(self.registry, self.temp_dir, "b", symbol="ETH/USDT:USDT")
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "not_comparable")
        by_key = {e["key"]: e for e in data["metric_comparability"]}
        self.assertEqual(
            by_key["initial_balance"]["comparability"], "comparable"
        )
        self.assertEqual(
            by_key["total_net_pnl"]["comparability"], "not_comparable"
        )
        self.assertEqual(
            by_key["sharpe_ratio"]["comparability"], "not_comparable"
        )

    def test_different_initial_balances(self):
        _register(self.registry, self.temp_dir, "a", initial_balance=1000.0)
        _register(self.registry, self.temp_dir, "b", initial_balance=100000.0)
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")
        by_key = {e["key"]: e for e in data["metric_comparability"]}
        self.assertEqual(
            by_key["total_net_pnl"]["comparability"], "not_comparable"
        )
        self.assertEqual(
            by_key["final_equity"]["comparability"], "not_comparable"
        )
        # Percentages are conditional, not automatically comparable.
        self.assertEqual(
            by_key["total_return_pct"]["comparability"], "conditional"
        )
        self.assertEqual(
            by_key["sharpe_ratio"]["comparability"], "conditional"
        )
        self.assertTrue(any("Initial balance" in w for w in data["warnings"]))

    def test_different_leverage(self):
        _register(
            self.registry, self.temp_dir, "a",
            portfolio_config={"initial_balance": 1000.0, "leverage": 1.0,
                              "max_margin_utilization": 0.6},
        )
        _register(
            self.registry, self.temp_dir, "b",
            portfolio_config={"initial_balance": 1000.0, "leverage": 3.0,
                              "max_margin_utilization": 0.6},
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")
        dims = {d["dimension"] for d in data["differences"]}
        self.assertIn("leverage", dims)
        self.assertIn("portfolio_config", dims)

    def test_different_fees(self):
        _register(
            self.registry, self.temp_dir, "a",
            cost_config={"taker_fee_rate": 0.0004, "slippage_rate": 0.0005},
        )
        _register(
            self.registry, self.temp_dir, "b",
            cost_config={"taker_fee_rate": 0.0010, "slippage_rate": 0.0005},
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")
        by_key = {e["key"]: e for e in data["metric_comparability"]}
        self.assertEqual(
            by_key["total_fees"]["comparability"], "not_comparable"
        )

    def test_different_slippage(self):
        _register(
            self.registry, self.temp_dir, "a",
            cost_config={"taker_fee_rate": 0.0004, "slippage_rate": 0.0005},
        )
        _register(
            self.registry, self.temp_dir, "b",
            cost_config={"taker_fee_rate": 0.0004, "slippage_rate": 0.0020},
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")

    def test_different_funding_datasets(self):
        _register(
            self.registry, self.temp_dir, "a", funding_dataset_id="fds_1"
        )
        _register(
            self.registry, self.temp_dir, "b", funding_dataset_id="fds_2"
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")
        by_key = {e["key"]: e for e in data["metric_comparability"]}
        self.assertEqual(
            by_key["total_funding_pnl"]["comparability"], "not_comparable"
        )

    def test_different_funding_timing_policies(self):
        _register(
            self.registry, self.temp_dir, "a",
            funding_timing_policy="Second-precision candle boundary matching",
        )
        _register(
            self.registry, self.temp_dir, "b",
            funding_timing_policy="Next-second settlement",
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")

    def test_different_symbols_not_comparable(self):
        _register(self.registry, self.temp_dir, "a", symbol="BTC/USDT:USDT")
        _register(self.registry, self.temp_dir, "b", symbol="ETH/USDT:USDT")
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "not_comparable")
        self.assertTrue(data["incompatibility_reasons"])
        for entry in data["metric_comparability"]:
            if entry["key"] == "initial_balance":
                # Descriptive config value — always comparable.
                self.assertEqual(entry["comparability"], "comparable")
            else:
                self.assertEqual(entry["comparability"], "not_comparable")

    def test_different_timeframes_not_comparable(self):
        _register(self.registry, self.temp_dir, "a", timeframe_minutes=60)
        _register(self.registry, self.temp_dir, "b", timeframe_minutes=240)
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "not_comparable")

    def test_different_ohlcv_datasets_not_comparable(self):
        _register(self.registry, self.temp_dir, "a", ohlcv_dataset_id="ds_1")
        _register(self.registry, self.temp_dir, "b", ohlcv_dataset_id="ds_2")
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "not_comparable")

    def test_different_strategy_parameters_not_comparable(self):
        _register(
            self.registry, self.temp_dir, "a",
            strategy_parameters={"fast_window": 5, "slow_window": 10},
        )
        _register(
            self.registry, self.temp_dir, "b",
            strategy_parameters={"fast_window": 10, "slow_window": 20},
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "not_comparable")

    def test_backtest_vs_walk_forward_not_comparable(self):
        _register(self.registry, self.temp_dir, "a", run_type="backtest")
        _register(
            self.registry, self.temp_dir, "b", run_type="walk_forward",
            num_folds=4,
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "not_comparable")

    def test_backtest_vs_walk_forward_compatible_flag_consistent(self):
        # Registry ignores run_type, so its ``compatible`` stays true for a
        # run_type-only difference; the API must not contradict the class.
        _register(self.registry, self.temp_dir, "a", run_type="backtest")
        _register(
            self.registry, self.temp_dir, "b", run_type="walk_forward",
            num_folds=4,
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "not_comparable")
        self.assertFalse(data["compatible"])

    def test_conditional_comparison_remains_compatible(self):
        _register(self.registry, self.temp_dir, "a", initial_balance=1000.0)
        _register(self.registry, self.temp_dir, "b", initial_balance=5000.0)
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["comparison_class"], "conditional")
        self.assertTrue(data["compatible"])


class TestCompareMaxDrawdownPct(_RealRegistryCompareBase):
    """max_drawdown_pct is sourced from the canonical report value only."""

    def test_value_loaded_from_report(self):
        _register(
            self.registry, self.temp_dir, "a", max_drawdown_pct=7.25
        )
        _register(
            self.registry, self.temp_dir, "b", max_drawdown_pct=3.5
        )
        data = self._post(["a", "b"]).json()
        self.assertEqual(data["runs"][0]["max_drawdown_pct"], 7.25)
        self.assertEqual(data["runs"][1]["max_drawdown_pct"], 3.5)

    def test_missing_report_file_yields_null_and_warning(self):
        rec_a = _register(self.registry, self.temp_dir, "a")
        _register(self.registry, self.temp_dir, "b")
        pathlib.Path(rec_a.report_path).unlink()
        data = self._post(["a", "b"]).json()
        self.assertIsNone(data["runs"][0]["max_drawdown_pct"])
        self.assertTrue(
            any("report file not found" in w for w in data["warnings"])
        )

    def test_report_hash_mismatch_yields_null_and_warning(self):
        rec_a = _register(self.registry, self.temp_dir, "a")
        _register(self.registry, self.temp_dir, "b")
        # Tamper with the report bytes so the stored SHA-256 no longer matches.
        pathlib.Path(rec_a.report_path).write_text(
            '{"tampered": true}', encoding="utf-8"
        )
        data = self._post(["a", "b"]).json()
        self.assertIsNone(data["runs"][0]["max_drawdown_pct"])
        self.assertTrue(
            any("sha-256 mismatch" in w.lower() for w in data["warnings"])
        )

    def test_undefined_metric_is_null_without_warning(self):
        _register(
            self.registry, self.temp_dir, "a", raw_text=json.dumps(
                {"backtest_report": {"performance": {}}}
            )
        )
        _register(self.registry, self.temp_dir, "b")
        data = self._post(["a", "b"]).json()
        self.assertIsNone(data["runs"][0]["max_drawdown_pct"])


class TestCompareMissingMetrics(_RealRegistryCompareBase):
    """Undefined metrics propagate as null (no hidden fallback)."""

    def test_walk_forward_nulls_preserved(self):
        _register(self.registry, self.temp_dir, "a", run_type="backtest")
        _register(
            self.registry, self.temp_dir, "b",
            run_type="walk_forward", num_folds=4,
            win_rate=None, profit_factor=None, expectancy=None,
            sharpe_ratio=None, sortino_ratio=None, return_pct=None,
        )
        data = self._post(["a", "b"]).json()
        row_b = next(r for r in data["runs"] if r["run_id"] == "b")
        self.assertIsNone(row_b["win_rate"])
        self.assertIsNone(row_b["sharpe_ratio"])
        self.assertIsNone(row_b["profit_factor"])
        self.assertIsNone(row_b["expectancy"])
        self.assertIsNone(row_b["total_return_pct"])


class TestRegistryLifecycleAfterError(_RealRegistryCompareBase):
    """A shared Registry connection must survive an error response."""

    def test_subsequent_request_after_404_succeeds(self):
        _register(self.registry, self.temp_dir, "a")
        _register(self.registry, self.temp_dir, "b")

        first = self._post(["a", "missing"])
        self.assertEqual(first.status_code, 404)

        # The shared connection must still be usable.
        second = self._post(["a", "b"])
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["run_ids"], ["a", "b"])


class TestAssessmentUnit(unittest.TestCase):
    """Direct unit tests for the classification service."""

    def test_load_max_drawdown_pct_never_derives_from_absolute(self):
        temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_dd_"))
        try:
            path, digest = _write_report(temp_dir, "x", max_drawdown_pct=9.0)
            record = dataclasses.replace(
                _make_record("x"),
                report_path=path,
                report_sha256=digest,
                initial_balance=1000.0,
                max_drawdown=50.0,
            )
            value, warning = load_max_drawdown_pct(record)
            self.assertEqual(value, 9.0)
            self.assertIsNone(warning)
            # 50 / 1000 * 100 = 5.0 would be the wrong derived value.
            self.assertNotEqual(value, 5.0)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_assess_comparison_conditional_reason_mentions_absolute(self):
        comparison = ExperimentComparison(
            run_ids=("a", "b"),
            runs=(
                dataclasses.replace(_make_record("a"), initial_balance=1000.0),
                dataclasses.replace(_make_record("b"), initial_balance=5000.0),
            ),
            compatible=True,
            incompatibility_notes=(),
            side_by_side={},
        )
        assessment = assess_comparison(comparison)
        self.assertEqual(assessment.comparison_class, Comparability.conditional)
        reasons = " ".join(
            e.reason or "" for e in assessment.metric_comparability
        )
        self.assertIn("absolute", reasons.lower())

    def test_malformed_structure_returns_warning(self):
        temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_dd_"))
        try:
            path = temp_dir / "bad.json"
            path.write_text(
                json.dumps({"backtest_report": []}), encoding="utf-8"
            )
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            record = dataclasses.replace(
                _make_record("x"), report_path=str(path), report_sha256=digest
            )
            value, warning = load_max_drawdown_pct(record)
            self.assertIsNone(value)
            self.assertIsNotNone(warning)
            self.assertIn("malformed", warning.lower())
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_non_dict_root_returns_warning(self):
        temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_dd_"))
        try:
            path = temp_dir / "list.json"
            path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            record = dataclasses.replace(
                _make_record("x"), report_path=str(path), report_sha256=digest
            )
            value, warning = load_max_drawdown_pct(record)
            self.assertIsNone(value)
            self.assertIsNotNone(warning)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_invalid_utf8_returns_warning(self):
        temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_dd_"))
        try:
            path = temp_dir / "bytes.json"
            path.write_bytes(b"\xff\xfe\x00\x00")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            record = dataclasses.replace(
                _make_record("x"), report_path=str(path), report_sha256=digest
            )
            value, warning = load_max_drawdown_pct(record)
            self.assertIsNone(value)
            self.assertIsNotNone(warning)
            self.assertIn("json", warning.lower())
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_explicit_null_backtest_report_returns_warning(self):
        temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_dd_"))
        try:
            path = temp_dir / "null_bt.json"
            path.write_text(
                json.dumps({"backtest_report": None}), encoding="utf-8"
            )
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            record = dataclasses.replace(
                _make_record("x"), report_path=str(path), report_sha256=digest
            )
            value, warning = load_max_drawdown_pct(record)
            self.assertIsNone(value)
            self.assertIsNotNone(warning)
            self.assertIn("malformed", warning.lower())
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_explicit_null_performance_returns_warning(self):
        temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_dd_"))
        try:
            path = temp_dir / "null_perf.json"
            path.write_text(
                json.dumps({"backtest_report": {"performance": None}}),
                encoding="utf-8",
            )
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            record = dataclasses.replace(
                _make_record("x"), report_path=str(path), report_sha256=digest
            )
            value, warning = load_max_drawdown_pct(record)
            self.assertIsNone(value)
            self.assertIsNotNone(warning)
            self.assertIn("malformed", warning.lower())
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_walk_forward_report_without_metric_returns_none_none(self):
        temp_dir = pathlib.Path(tempfile.mkdtemp(prefix="vexora_dd_"))
        try:
            path = temp_dir / "wf.json"
            path.write_text(
                json.dumps({"schema_version": "vexora.walkforward.report.v1"}),
                encoding="utf-8",
            )
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            record = dataclasses.replace(
                _make_record("x"), report_path=str(path), report_sha256=digest
            )
            value, warning = load_max_drawdown_pct(record)
            self.assertIsNone(value)
            self.assertIsNone(warning)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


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
