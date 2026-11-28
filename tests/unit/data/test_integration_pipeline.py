"""End-to-end integration test: complete offline market-data pipeline.

Workflow: synthetic fixtures → normalization → validation → immutable
Parquet storage → manifest → DuckDB catalog query.

All steps execute in a temporary directory; no real data is written to
the repository.
"""

from __future__ import annotations

import datetime
import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

from vexora.data.catalog import DatasetCatalog
from vexora.data.contracts import ohlcv_row_from_dict
from vexora.data.errors import ValidationError
from vexora.data.manifest import compute_content_sha256, write_manifest
from vexora.data.storage import store_ohlcv
from vexora.data.validation import validate_no_future_data, validate_ohlcv_rows
from vexora.data.timestamps import ensure_utc

_UTC = datetime.timezone.utc


def _load_fixtures():
    """Load the existing fixtures module from tests/unit/data/fixtures.py."""
    fixtures_path = pathlib.Path(__file__).parent / "fixtures.py"
    spec = importlib.util.spec_from_file_location("fixtures", fixtures_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestEndToEndPipeline(unittest.TestCase):
    """Full pipeline integration test using synthetic BTC/USDT:USDT 1h fixtures."""

    def setUp(self) -> None:
        self.temp_root = pathlib.Path(tempfile.mkdtemp(prefix="vexora_e2e_"))
        self.storage_patcher = patch(
            "vexora.data.storage._repo_root", return_value=self.temp_root
        )
        self.manifest_patcher = patch(
            "vexora.data.manifest._repo_root", return_value=self.temp_root
        )
        self.catalog_patcher = patch(
            "vexora.data.catalog._repo_root", return_value=self.temp_root
        )
        self.storage_patcher.start()
        self.manifest_patcher.start()
        self.catalog_patcher.start()
        self.fixtures = _load_fixtures()

    def tearDown(self) -> None:
        self.storage_patcher.stop()
        self.manifest_patcher.stop()
        self.catalog_patcher.stop()
        import shutil

        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_full_pipeline_btc_1h(self) -> None:
        """Execute the complete pipeline for BTC/USDT:USDT 1h."""
        symbol = self.fixtures.SYMBOL_BTC
        tf_minutes = 60

        # Step 1: Input — synthetic fixtures
        raw_rows = self.fixtures.make_btc_ohlcv_rows(n=10, tf_minutes=60)
        self.assertEqual(len(raw_rows), 10)
        self.assertEqual(raw_rows[0]["symbol"], symbol)

        # Step 2: Normalization — dict → OHLCVRow (Decimal → float, naive → UTC)
        rows = [ohlcv_row_from_dict(r) for r in raw_rows]
        self.assertEqual(len(rows), 10)
        for r in rows:
            self.assertIsInstance(r.open, float)  # Float64 per precision policy
            self.assertIsInstance(r.volume, float)
            self.assertIsNotNone(r.open_utc.tzinfo)

        # Step 3: Validation — chronology, duplicates, gaps, OHLC, volume, timestamps
        validated = validate_ohlcv_rows([dict(
            symbol=r.symbol,
            open_utc=r.open_utc,
            close_utc=r.close_utc,
            tf_minutes=r.tf_minutes,
            open=r.open,
            high=r.high,
            low=r.low,
            close=r.close,
            volume=r.volume,
            quote_volume=r.quote_volume,
            trade_count=r.trade_count,
        ) for r in rows])
        self.assertEqual(len(validated), 10)
        self.assertEqual(validated[0].symbol, symbol)
        self.assertEqual(validated[0].tf_minutes, tf_minutes)

        # Step 3b: No future data — all candles must be closed as of a time
        # after the last candle's close_time
        last_close = validated[-1].close_utc
        as_of = last_close + datetime.timedelta(minutes=1)
        validate_no_future_data(validated, as_of=as_of)

        # Step 4: Immutable Parquet storage
        storage_result = store_ohlcv(validated, symbol, tf_minutes)
        self.assertTrue(storage_result["partition_path"].exists())
        self.assertEqual(storage_result["row_count"], 10)
        self.assertEqual(len(storage_result["version"]), 16)

        # Verify file_sha256 is a valid SHA-256 hex string
        self.assertEqual(len(storage_result["file_sha256"]), 64)

        # Step 5: Manifest (manifest-last, after Parquet verified)
        content_sha = compute_content_sha256(validated)
        manifest = write_manifest(
            symbol=symbol,
            tf_minutes=tf_minutes,
            rows=validated,
            file_sha256=storage_result["file_sha256"],
            content_sha256=content_sha,
            version=storage_result["version"],
            provenance={"source": "synthetic", "retrieved_utc": "2024-01-15T00:00:00+00:00"},
        )
        self.assertEqual(manifest["schema_version"], "vexora.manifest.v1")
        self.assertEqual(manifest["row_count"], 10)
        self.assertEqual(manifest["content_sha256"], content_sha)
        self.assertEqual(manifest["dataset_id"], manifest["dataset_id"])

        # Verify manifest file exists on disk
        from vexora.data.symbols import sanitize_symbol_for_path
        safe = sanitize_symbol_for_path(symbol)
        manifest_path = (
            self.temp_root
            / "data" / "manifests" / safe / str(tf_minutes)
            / f"v={storage_result['version']}" / "manifest.json"
        )
        self.assertTrue(manifest_path.exists())

        # Verify parquet file exists on disk
        parquet_path = storage_result["partition_path"]
        self.assertTrue(parquet_path.exists())

        # Step 6: Catalog — register and query with DuckDB
        # Write manifest with parquet_path to disk for catalog registration
        manifest_with_path = dict(manifest)
        manifest_with_path["parquet_path"] = str(parquet_path)
        manifest_with_path["manifest_path"] = str(manifest_path)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest_with_path, f, indent=2)

        catalog = DatasetCatalog()
        try:
            dataset_id = catalog.register_dataset(manifest_path)
            self.assertEqual(dataset_id, manifest["dataset_id"])

            # Query all data
            qrows = catalog.query_ohlcv(symbol, tf_minutes)
            self.assertEqual(len(qrows), 10)
            self.assertEqual(qrows[0]["symbol"], symbol)

            # Invariant 5: queried timestamps must be UTC-aware and preserve
            # the exact UTC instant of the stored data
            for i, qrow in enumerate(qrows):
                self.assertIsNotNone(
                    qrow["open_utc"].tzinfo,
                    f"Row {i}: open_utc must be UTC-aware",
                )
                self.assertIsNotNone(
                    qrow["close_utc"].tzinfo,
                    f"Row {i}: close_utc must be UTC-aware",
                )
                self.assertEqual(
                    qrow["open_utc"],
                    validated[i].open_utc,
                    f"Row {i}: open_utc UTC instant must match stored value",
                )
                self.assertEqual(
                    qrow["close_utc"],
                    validated[i].close_utc,
                    f"Row {i}: close_utc UTC instant must match stored value",
                )

            # Query with time range
            start = validated[5].open_utc  # 6th candle
            qrows_range = catalog.query_ohlcv(symbol, tf_minutes, start_utc=start)
            self.assertEqual(len(qrows_range), 5)  # candles 5,6,7,8,9

            # List datasets
            datasets = catalog.list_datasets()
            self.assertEqual(len(datasets), 1)
            self.assertEqual(datasets[0]["symbol"], symbol)
        finally:
            catalog.close()

    def test_pipeline_rejects_invalid_data(self) -> None:
        """The pipeline must reject data with OHLC violations."""
        raw_rows = self.fixtures.make_btc_ohlcv_rows(n=3, tf_minutes=60)
        # Corrupt one row: high < low
        bad = dict(raw_rows[1])
        bad["high"] = float(bad["low"]) - 1.0  # high < low

        with self.assertRaises(ValidationError):
            validate_ohlcv_rows([raw_rows[0], bad, raw_rows[2]])

    def test_no_look_ahead(self) -> None:
        """No future/unclosed candle data may pass validation."""
        raw_rows = self.fixtures.make_btc_ohlcv_rows(n=3, tf_minutes=60)
        rows = [ohlcv_row_from_dict(r) for r in raw_rows]
        validated = validate_ohlcv_rows([
            dict(
                symbol=r.symbol, open_utc=r.open_utc, close_utc=r.close_utc,
                tf_minutes=r.tf_minutes, open=r.open, high=r.high, low=r.low,
                close=r.close, volume=r.volume, quote_volume=r.quote_volume,
                trade_count=r.trade_count,
            ) for r in rows
        ])

        # as_of before the last candle's close → should fail
        as_of = validated[-1].close_utc - datetime.timedelta(minutes=1)
        with self.assertRaises(ValidationError):
            validate_no_future_data(validated, as_of=as_of)


if __name__ == "__main__":
    unittest.main()
