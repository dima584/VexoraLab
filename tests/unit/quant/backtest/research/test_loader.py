"""Unit tests for vexora.quant.backtest.research.loader (Task 1.4).

Synthetic candles only; no exchange API calls. The Data Layer is exercised
through a patched repository root so no real ``data/`` directory is touched.
"""

from __future__ import annotations

import datetime
import shutil
import tempfile
import unittest
from unittest.mock import patch

from vexora.data.catalog import DatasetCatalog
from vexora.data.contracts import ohlcv_row_from_dict
from vexora.data.manifest import compute_content_sha256, write_manifest
from vexora.data.storage import store_ohlcv
from vexora.data.symbols import sanitize_symbol_for_path
from vexora.data.timestamps import ensure_utc

from vexora.quant.backtest.research.loader import (
    DatasetLoader,
    DatasetNotFoundError,
    InvalidRangeError,
    load_dataset,
)

_UTC = datetime.timezone.utc
_SYMBOL = "BTC/USDT:USDT"
_TF = 60


def _make_temp_root():
    return __import__("pathlib").Path(tempfile.mkdtemp())


def _make_rows(start_hour: int = 10, count: int = 5):
    rows = []
    for i in range(count):
        open_utc = datetime.datetime(2024, 1, 15, start_hour + i, 0, 0, tzinfo=_UTC)
        close_utc = open_utc + datetime.timedelta(hours=1)
        rows.append(
            ohlcv_row_from_dict(
                {
                    "symbol": _SYMBOL,
                    "open_utc": open_utc,
                    "close_utc": close_utc,
                    "tf_minutes": _TF,
                    "open": 100.0 + i,
                    "high": 101.0 + i,
                    "low": 99.0 + i,
                    "close": 100.0 + i,
                    "volume": 1.0 + i,
                    "quote_volume": 1000.0 + i * 100,
                    "trade_count": 10,
                }
            )
        )
    return rows


def _register(rows, symbol=_SYMBOL, tf_minutes=_TF):
    """Store + manifest + register; return (catalog, dataset_id)."""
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
    # Build manifest path relative to the same patched repo root.
    from vexora.data.manifest import _manifests_root

    mp = _manifests_root() / safe / str(tf_minutes) / f"v={store_result['version']}" / "manifest.json"
    manifest["parquet_path"] = str(store_result["partition_path"])
    catalog = DatasetCatalog()
    dataset_id = catalog.register_dataset(mp)
    catalog.close()
    return dataset_id


class TestDatasetLoader(unittest.TestCase):
    """Loader unit tests backed by a temp Data Layer root."""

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
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def _loader(self) -> DatasetLoader:
        return DatasetLoader(catalog=DatasetCatalog())

    def test_load_registered_dataset(self) -> None:
        rows = _make_rows()
        dataset_id = _register(rows)
        loader = self._loader()
        try:
            candles = loader.load(symbol=_SYMBOL, tf_minutes=_TF)
        finally:
            loader.close()

        self.assertEqual(len(candles), 5)
        self.assertEqual(dataset_id, loader.find_dataset_id(_SYMBOL, _TF))
        # Chronological and UTC-aware.
        previous = None
        for row in candles:
            self.assertIsNotNone(row.open_utc.tzinfo)
            self.assertEqual(row.open_utc.utcoffset(), _UTC.utcoffset(None))
            if previous is not None:
                self.assertGreater(row.open_utc, previous)
            previous = row.open_utc
        # OHLCVRow validation already applied (constructor enforces OHLC).

    def test_missing_dataset_raises(self) -> None:
        loader = self._loader()
        try:
            with self.assertRaises(DatasetNotFoundError):
                loader.load(symbol=_SYMBOL, tf_minutes=_TF)
        finally:
            loader.close()

    def test_invalid_range_start_after_end(self) -> None:
        _register(_make_rows())
        loader = self._loader()
        try:
            start = datetime.datetime(2024, 1, 15, 12, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)
            with self.assertRaises(InvalidRangeError):
                loader.load(symbol=_SYMBOL, tf_minutes=_TF, start_utc=start, end_utc=end)
        finally:
            loader.close()

    def test_naive_bound_rejected(self) -> None:
        _register(_make_rows())
        loader = self._loader()
        try:
            with self.assertRaises(InvalidRangeError):
                loader.load(
                    symbol=_SYMBOL,
                    tf_minutes=_TF,
                    start_utc=datetime.datetime(2024, 1, 15, 10, 0, 0),
                )
        finally:
            loader.close()

    def test_empty_range_returns_empty(self) -> None:
        _register(_make_rows(start_hour=10, count=5))
        loader = self._loader()
        try:
            start = datetime.datetime(2024, 1, 15, 20, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 21, 0, 0, tzinfo=_UTC)
            candles = loader.load(symbol=_SYMBOL, tf_minutes=_TF, start_utc=start, end_utc=end)
        finally:
            loader.close()
        self.assertEqual(candles, [])

    def test_time_filter_applied(self) -> None:
        _register(_make_rows(start_hour=10, count=5))
        loader = self._loader()
        try:
            start = datetime.datetime(2024, 1, 15, 12, 0, 0, tzinfo=_UTC)
            candles = loader.load(symbol=_SYMBOL, tf_minutes=_TF, start_utc=start)
        finally:
            loader.close()
        # 12:00,13:00,14:00 open → 3 candles >= 12:00
        self.assertEqual(len(candles), 3)
        self.assertEqual(candles[0].open_utc.hour, 12)

    def test_load_dataset_convenience(self) -> None:
        _register(_make_rows())
        candles = load_dataset(symbol=_SYMBOL, tf_minutes=_TF)
        self.assertEqual(len(candles), 5)


if __name__ == "__main__":
    unittest.main()
