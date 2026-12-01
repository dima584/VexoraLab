"""CLI tests for examples/run_historical_backtest.py.

Tests the actual CLI parser behavior by importing the example module and
invoking its main() with mocked dependencies. Does not reproduce an
independent argparse parser.
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from vexora.data.catalog import DatasetCatalog
from vexora.data.ingestion import IngestionPipeline
from vexora.quant.backtest.research import ResearchResult

# Import the actual example module to test its real parser.
from examples import run_historical_backtest as cli_module

_UTC = datetime.timezone.utc
_SYMBOL = "BTC/USDT:USDT"
_TF = 60
_DATASET_ID = "98cadafddd20ca0903409f2a01fac8cfd39c9b799ed98398948fef51eb30f8b1"


class _FakeResult:
    """Fake ResearchResult for testing CLI output."""

    def __init__(self) -> None:
        self.dataset_id = _DATASET_ID
        self.funding_dataset_id = None
        self.symbol = _SYMBOL
        self.tf_minutes = _TF
        self.strategy_name = "SMA Crossover"
        self.strategy_parameters = {
            "symbol": _SYMBOL,
            "fast_window": 5,
            "slow_window": 10,
            "quantity": 0.001,
            "stop_loss_pct": 0.05,
            "take_profit_pct": 0.10,
        }
        self.signals = ()
        self.report = {
            "schema_version": "vexora.backtest.report.v1",
            "symbol": _SYMBOL,
            "timeframe_minutes": _TF,
            "execution_diagnostics": {
                "total_signals_generated": 7,
                "accepted_signals": 1,
                "rejected_signals": 5,
                "unfilled_signals": 1,
                "rejection_reasons": {"insufficient margin": 5},
                "rejection_details": [],
                "unfilled_details": [],
                "executed_trades": 0,
                "open_position": False,
            },
            "trades": [],
            "equity_curve": [],
            "open_position": None,
        }
        self.performance_metrics = MagicMock()
        self.performance_metrics.closed_trades = 0
        self.performance_metrics.total_net_pnl = -10.0
        self.performance_metrics.total_return_pct = -1.0
        self.performance_metrics.total_fees = 0.0
        self.performance_metrics.total_funding_pnl = 0.0
        self.performance_metrics.funding_payments_count = 0
        self.performance_metrics.max_drawdown_absolute = 5.0
        self.performance_metrics.max_drawdown_pct = 0.5
        self.performance_metrics.sharpe_ratio = None
        self.performance_metrics.sortino_ratio = None
        self.cost_config = {
            "taker_fee_rate": 0.0004,
            "slippage_rate": 0.0005,
        }
        self.portfolio_config = {
            "initial_balance": 1000.0,
            "leverage": 1.0,
            "max_margin_utilization": 0.60,
        }


class TestCLIDatasetId(unittest.TestCase):
    """Tests for --dataset-id CLI argument using the actual example parser."""

    def test_dataset_id_parsed(self) -> None:
        """--dataset-id is parsed by the actual example parser."""
        # Use the real parser from the example module by calling main with
        # mocked dependencies, and verify dataset_id flows through.
        with patch.object(sys, "argv", ["cli", "--dataset-id", _DATASET_ID]):
            with patch.object(cli_module, "DatasetCatalog") as mock_catalog_cls:
                mock_catalog = MagicMock()
                mock_catalog.list_datasets.return_value = [
                    {
                        "dataset_id": _DATASET_ID,
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 4416,
                        "first_open_utc": datetime.datetime(
                            2026, 5, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 11, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                    }
                ]
                mock_catalog_cls.return_value = mock_catalog

                with patch.object(cli_module, "run_historical_backtest") as mock_run:
                    mock_run.return_value = _FakeResult()
                    with patch.object(
                        cli_module, "build_research_report"
                    ) as mock_build:
                        mock_build.return_value = {"schema_version": "v1"}
                        with patch.object(cli_module, "export_report") as mock_export:
                            mock_export.return_value = pathlib.Path("reports/x.json")
                            cli_module.main()
        # Verify run_historical_backtest was called with dataset_id
        call_kwargs = mock_run.call_args[1]
        self.assertEqual(call_kwargs["dataset_id"], _DATASET_ID)

    def test_no_dataset_id_single_match_auto_selected(self) -> None:
        """Without --dataset-id and a single match, dataset_id is None (auto-select)."""
        with patch.object(sys, "argv", ["cli"]):
            with patch.object(cli_module, "DatasetCatalog") as mock_catalog_cls:
                mock_catalog = MagicMock()
                mock_catalog.list_datasets.return_value = [
                    {
                        "dataset_id": _DATASET_ID,
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 4416,
                        "first_open_utc": datetime.datetime(
                            2026, 5, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 11, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                    }
                ]
                mock_catalog_cls.return_value = mock_catalog

                with patch.object(cli_module, "run_historical_backtest") as mock_run:
                    mock_run.return_value = _FakeResult()
                    with patch.object(cli_module, "build_research_report"):
                        with patch.object(cli_module, "export_report"):
                            cli_module.main()
        call_kwargs = mock_run.call_args[1]
        self.assertIsNone(call_kwargs["dataset_id"])

    def test_no_dataset_id_multiple_matches_ambiguity_error(self) -> None:
        """Without --dataset-id and multiple matches, exit code 2 with ambiguity error."""
        with patch.object(sys, "argv", ["cli"]):
            with patch.object(cli_module, "DatasetCatalog") as mock_catalog_cls:
                mock_catalog = MagicMock()
                mock_catalog.list_datasets.return_value = [
                    {
                        "dataset_id": "aaaa1111",
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 100,
                        "first_open_utc": datetime.datetime(
                            2026, 5, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 5, 30, 0, 0, 0, tzinfo=_UTC
                        ),
                    },
                    {
                        "dataset_id": "bbbb2222",
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 100,
                        "first_open_utc": datetime.datetime(
                            2026, 6, 1, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 6, 2, 0, 0, 0, tzinfo=_UTC
                        ),
                    },
                ]
                mock_catalog_cls.return_value = mock_catalog

                rc = cli_module.main()
        self.assertEqual(rc, 2)

    def test_dataset_id_not_found_error(self) -> None:
        """--dataset-id that doesn't match any registered dataset → exit 2."""
        with patch.object(
            sys, "argv", ["cli", "--dataset-id", "nonexistent_id"]
        ):
            with patch.object(cli_module, "DatasetCatalog") as mock_catalog_cls:
                mock_catalog = MagicMock()
                mock_catalog.list_datasets.return_value = [
                    {
                        "dataset_id": _DATASET_ID,
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 4416,
                        "first_open_utc": datetime.datetime(
                            2026, 5, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 11, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                    }
                ]
                mock_catalog_cls.return_value = mock_catalog

                rc = cli_module.main()
        self.assertEqual(rc, 2)

    def test_quantity_parsed(self) -> None:
        """--quantity is parsed by the actual example parser."""
        with patch.object(sys, "argv", ["cli", "--quantity", "0.5"]):
            with patch.object(cli_module, "DatasetCatalog") as mock_catalog_cls:
                mock_catalog = MagicMock()
                mock_catalog.list_datasets.return_value = [
                    {
                        "dataset_id": _DATASET_ID,
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 4416,
                        "first_open_utc": datetime.datetime(
                            2026, 5, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 11, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                    }
                ]
                mock_catalog_cls.return_value = mock_catalog

                with patch.object(cli_module, "run_historical_backtest") as mock_run:
                    mock_run.return_value = _FakeResult()
                    with patch.object(cli_module, "build_research_report"):
                        with patch.object(cli_module, "export_report"):
                            cli_module.main()
        call_kwargs = mock_run.call_args[1]
        self.assertEqual(call_kwargs["strategy"].parameters["quantity"], 0.5)

    def test_output_dir_parsed(self) -> None:
        """--output-dir is parsed by the actual example parser."""
        out_dir = pathlib.Path("reports/custom")
        with patch.object(
            sys, "argv", ["cli", "--output-dir", str(out_dir)]
        ):
            with patch.object(cli_module, "DatasetCatalog") as mock_catalog_cls:
                mock_catalog = MagicMock()
                mock_catalog.list_datasets.return_value = [
                    {
                        "dataset_id": _DATASET_ID,
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 4416,
                        "first_open_utc": datetime.datetime(
                            2026, 5, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 11, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                    }
                ]
                mock_catalog_cls.return_value = mock_catalog

                with patch.object(cli_module, "run_historical_backtest") as mock_run:
                    mock_run.return_value = _FakeResult()
                    with patch.object(cli_module, "build_research_report"):
                        with patch.object(cli_module, "export_report") as mock_export:
                            mock_export.return_value = out_dir / "report.json"
                            cli_module.main()
        # Verify export_report was called with the custom output dir
        call_kwargs = mock_export.call_args[1]
        self.assertEqual(call_kwargs["output_dir"], out_dir)


class TestReportMetadata(unittest.TestCase):
    """Tests that report metadata retains selected dataset_id."""

    def test_report_contains_dataset_id(self) -> None:
        """The exported research report includes the selected dataset_id."""
        with patch.object(sys, "argv", ["cli", "--dataset-id", _DATASET_ID]):
            with patch.object(cli_module, "DatasetCatalog") as mock_catalog_cls:
                mock_catalog = MagicMock()
                mock_catalog.list_datasets.return_value = [
                    {
                        "dataset_id": _DATASET_ID,
                        "symbol": _SYMBOL,
                        "tf_minutes": _TF,
                        "row_count": 4416,
                        "first_open_utc": datetime.datetime(
                            2026, 5, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                        "last_open_utc": datetime.datetime(
                            2026, 11, 29, 0, 0, 0, tzinfo=_UTC
                        ),
                    }
                ]
                mock_catalog_cls.return_value = mock_catalog

                fake_result = _FakeResult()
                with patch.object(cli_module, "run_historical_backtest") as mock_run:
                    mock_run.return_value = fake_result
                    with patch.object(
                        cli_module, "build_research_report"
                    ) as mock_build:
                        mock_build.return_value = {
                            "schema_version": "vexora.research.report.v1",
                            "dataset_id": _DATASET_ID,
                            "symbol": _SYMBOL,
                            "timeframe_minutes": _TF,
                        }
                        with patch.object(cli_module, "export_report") as mock_export:
                            mock_export.return_value = pathlib.Path("reports/x.json")
                            cli_module.main()
        # Verify build_research_report was called with dataset_id
        call_kwargs = mock_build.call_args[1]
        self.assertEqual(call_kwargs["dataset_id"], _DATASET_ID)


if __name__ == "__main__":
    unittest.main()
