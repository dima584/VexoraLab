"""Unit tests for vexora.data.catalog — DuckDB dataset registry."""

from __future__ import annotations

import datetime
import json
import unittest
from unittest.mock import patch

from vexora.data.catalog import DatasetCatalog
from vexora.data.contracts import ohlcv_row_from_dict
from vexora.data.manifest import compute_content_sha256, write_manifest
from vexora.data.storage import store_ohlcv
from vexora.data.timestamps import ensure_utc

_UTC = datetime.timezone.utc


def _make_temp_root():
    import tempfile

    return __import__("pathlib").Path(tempfile.mkdtemp())


def _make_rows(count: int = 3, start_hour: int = 10):
    rows = []
    for i in range(count):
        open_utc = datetime.datetime(2024, 1, 15, start_hour + i, 0, 0, tzinfo=_UTC)
        close_utc = open_utc + datetime.timedelta(hours=1)
        rows.append(
            ohlcv_row_from_dict(
                {
                    "symbol": "BTC/USDT:USDT",
                    "open_utc": open_utc,
                    "close_utc": close_utc,
                    "tf_minutes": 60,
                    "open": 45000.0 + i * 10,
                    "high": 45100.0 + i * 10,
                    "low": 44900.0 + i * 10,
                    "close": 45050.0 + i * 10,
                    "volume": 10.5 + i,
                    "quote_volume": 472500.0 + i * 1000,
                    "trade_count": 100 + i * 10,
                }
            )
        )
    return rows


class TestCatalog(unittest.TestCase):
    """Test DuckDB catalog registration and queries."""

    def setUp(self) -> None:
        self.temp_root = _make_temp_root()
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

    def tearDown(self) -> None:
        self.storage_patcher.stop()
        self.manifest_patcher.stop()
        self.catalog_patcher.stop()
        import shutil

        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_register_and_query(self) -> None:
        rows = _make_rows(3)
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        content_sha = compute_content_sha256(rows)
        manifest = write_manifest(
            symbol="BTC/USDT:USDT",
            tf_minutes=60,
            rows=rows,
            file_sha256=result["file_sha256"],
            content_sha256=content_sha,
            version=result["version"],
        )

        # Manifest was already written to disk by write_manifest; locate it
        from vexora.data.symbols import sanitize_symbol_for_path

        safe = sanitize_symbol_for_path("BTC/USDT:USDT")
        mp = (
            self.temp_root
            / "data"
            / "manifests"
            / safe
            / "60"
            / f"v={result['version']}"
            / "manifest.json"
        )
        self.assertTrue(mp.exists(), f"Manifest not found at {mp}")

        # Add parquet_path for catalog registration
        manifest["parquet_path"] = str(result["partition_path"])

        catalog = DatasetCatalog()
        try:
            dataset_id = catalog.register_dataset(mp)
            self.assertEqual(dataset_id, manifest["dataset_id"])

            # Query data
            qrows = catalog.query_ohlcv("BTC/USDT:USDT", 60)
            self.assertEqual(len(qrows), 3)
            self.assertEqual(qrows[0]["symbol"], "BTC/USDT:USDT")

            # Query with time filter
            start = datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=_UTC)
            qrows2 = catalog.query_ohlcv(
                "BTC/USDT:USDT", 60, start_utc=start
            )
            self.assertEqual(len(qrows2), 2)  # 11:00 and 12:00 candles

            # List datasets
            datasets = catalog.list_datasets()
            self.assertEqual(len(datasets), 1)
            self.assertEqual(datasets[0]["symbol"], "BTC/USDT:USDT")
        finally:
            catalog.close()

    def test_query_unknown_symbol_returns_empty(self) -> None:
        catalog = DatasetCatalog()
        try:
            rows = catalog.query_ohlcv("UNKNOWN/USDT:USDT", 60)
            self.assertEqual(rows, [])
        finally:
            catalog.close()

    def test_register_twice_raises(self) -> None:
        rows = _make_rows(2)
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        content_sha = compute_content_sha256(rows)
        manifest = write_manifest(
            symbol="BTC/USDT:USDT",
            tf_minutes=60,
            rows=rows,
            file_sha256=result["file_sha256"],
            content_sha256=content_sha,
            version=result["version"],
        )

        from vexora.data.symbols import sanitize_symbol_for_path

        safe = sanitize_symbol_for_path("BTC/USDT:USDT")
        mp = (
            self.temp_root
            / "data"
            / "manifests"
            / safe
            / "60"
            / f"v={result['version']}"
            / "manifest.json"
        )
        manifest["parquet_path"] = str(result["partition_path"])

        catalog = DatasetCatalog()
        try:
            catalog.register_dataset(mp)
            with self.assertRaises(Exception):
                catalog.register_dataset(mp)  # duplicate
        finally:
            catalog.close()

    def test_query_ohlcv_returns_utc_aware_timestamps(self) -> None:
        """query_ohlcv must return UTC-aware timestamps (invariant 5)."""
        rows = _make_rows(3)
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        content_sha = compute_content_sha256(rows)
        manifest = write_manifest(
            symbol="BTC/USDT:USDT",
            tf_minutes=60,
            rows=rows,
            file_sha256=result["file_sha256"],
            content_sha256=content_sha,
            version=result["version"],
        )

        from vexora.data.symbols import sanitize_symbol_for_path

        safe = sanitize_symbol_for_path("BTC/USDT:USDT")
        mp = (
            self.temp_root
            / "data"
            / "manifests"
            / safe
            / "60"
            / f"v={result['version']}"
            / "manifest.json"
        )
        manifest["parquet_path"] = str(result["partition_path"])

        catalog = DatasetCatalog()
        try:
            catalog.register_dataset(mp)
            qrows = catalog.query_ohlcv("BTC/USDT:USDT", 60)
            self.assertEqual(len(qrows), 3)
            for qrow in qrows:
                self.assertIsNotNone(
                    qrow["open_utc"].tzinfo,
                    "query_ohlcv must return UTC-aware open_utc",
                )
                self.assertIsNotNone(
                    qrow["close_utc"].tzinfo,
                    "query_ohlcv must return UTC-aware close_utc",
                )
                # The UTC instant must match the stored value
                self.assertEqual(qrow["open_utc"].utcoffset(), _UTC.utcoffset(None))
                self.assertEqual(qrow["close_utc"].utcoffset(), _UTC.utcoffset(None))
        finally:
            catalog.close()

    def test_list_datasets_returns_utc_aware_timestamps(self) -> None:
        """list_datasets must return UTC-aware timestamps (invariant 5)."""
        rows = _make_rows(3)
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        content_sha = compute_content_sha256(rows)
        manifest = write_manifest(
            symbol="BTC/USDT:USDT",
            tf_minutes=60,
            rows=rows,
            file_sha256=result["file_sha256"],
            content_sha256=content_sha,
            version=result["version"],
        )

        from vexora.data.symbols import sanitize_symbol_for_path

        safe = sanitize_symbol_for_path("BTC/USDT:USDT")
        mp = (
            self.temp_root
            / "data"
            / "manifests"
            / safe
            / "60"
            / f"v={result['version']}"
            / "manifest.json"
        )
        manifest["parquet_path"] = str(result["partition_path"])

        catalog = DatasetCatalog()
        try:
            catalog.register_dataset(mp)
            datasets = catalog.list_datasets()
            self.assertEqual(len(datasets), 1)
            for field in ("first_open_utc", "last_open_utc", "created_utc"):
                self.assertIsNotNone(
                    datasets[0][field].tzinfo,
                    f"list_datasets must return UTC-aware {field}",
                )
        finally:
            catalog.close()


if __name__ == "__main__":
    unittest.main()
