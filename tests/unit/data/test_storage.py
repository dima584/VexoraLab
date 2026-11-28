"""Unit tests for vexora.data.storage — immutable Parquet storage."""

from __future__ import annotations

import datetime
import unittest
from unittest.mock import patch
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from vexora.data.contracts import ohlcv_row_from_dict
from vexora.data.errors import StorageError
from vexora.data.storage import (
    OHLCV_COLUMNS,
    OHLCV_SCHEMA,
    compute_file_sha256,
    read_parquet,
    store_ohlcv,
)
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


class TestStorage(unittest.TestCase):
    """Test immutable Parquet storage."""

    def setUp(self) -> None:
        self.temp_root = _make_temp_root()
        self.patcher = patch("vexora.data.storage._repo_root", return_value=self.temp_root)
        self.patcher.start()

    def tearDown(self) -> None:
        self.patcher.stop()
        import shutil

        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_store_and_read_roundtrip(self) -> None:
        rows = _make_rows(3)
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        self.assertIn("partition_path", result)
        self.assertIn("version", result)
        self.assertIn("file_sha256", result)
        self.assertEqual(result["row_count"], 3)
        self.assertEqual(len(result["version"]), 16)

        # Verify file exists
        self.assertTrue(result["partition_path"].exists())

        # Read back
        from vexora.data.storage import read_parquet

        table = read_parquet(result["partition_path"])
        self.assertEqual(table.num_rows, 3)
        self.assertEqual(table.num_columns, len(OHLCV_COLUMNS))

        # Verify column names
        self.assertEqual(table.column_names, OHLCV_COLUMNS)

    def test_no_clobber(self) -> None:
        rows = _make_rows(2)
        store_ohlcv(rows, "BTC/USDT:USDT", 60)

        # Same content → same version → should raise StorageError
        with self.assertRaises(StorageError):
            store_ohlcv(rows, "BTC/USDT:USDT", 60)

    def test_different_content_different_version(self) -> None:
        rows_a = _make_rows(2, start_hour=10)
        rows_b = _make_rows(2, start_hour=20)  # different prices → different hash
        result_a = store_ohlcv(rows_a, "BTC/USDT:USDT", 60)
        result_b = store_ohlcv(rows_b, "BTC/USDT:USDT", 60)
        self.assertNotEqual(result_a["version"], result_b["version"])

    def test_compute_file_sha256(self) -> None:
        import tempfile
        import hashlib

        tmp = __import__("pathlib").Path(tempfile.mktemp())
        tmp.write_bytes(b"hello world")
        expected = hashlib.sha256(b"hello world").hexdigest()
        self.assertEqual(compute_file_sha256(tmp), expected)
        tmp.unlink(missing_ok=True)

    def test_empty_rows_raises(self) -> None:
        with self.assertRaises(StorageError):
            store_ohlcv([], "BTC/USDT:USDT", 60)

    def test_utc_instant_preserved_across_parquet(self) -> None:
        """UTC instant must be preserved across Parquet write/read boundary.

        Timestamps are stored as naive UTC in Parquet (Windows compatibility).
        Reading back must yield the exact same UTC instant; the caller is
        responsible for re-attaching UTC tzinfo.
        """
        known_open = datetime.datetime(2024, 6, 15, 14, 30, 0, tzinfo=_UTC)
        known_close = known_open + datetime.timedelta(hours=1)
        rows = [
            ohlcv_row_from_dict(
                {
                    "symbol": "BTC/USDT:USDT",
                    "open_utc": known_open,
                    "close_utc": known_close,
                    "tf_minutes": 60,
                    "open": 45000.0,
                    "high": 45100.0,
                    "low": 44900.0,
                    "close": 45050.0,
                    "volume": 10.5,
                    "quote_volume": 472500.0,
                    "trade_count": 100,
                }
            )
        ]
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        from vexora.data.storage import read_parquet

        table = read_parquet(result["partition_path"])
        open_col = table.column("open_utc")
        # Verify UTC tz metadata is restored at the Arrow level
        self.assertEqual(open_col.type, pa.timestamp("us", tz="UTC"))
        # Cast back to naive to compare values without zoneinfo resolution
        naive_open = open_col.cast(pa.timestamp("us")).to_pylist()[0]
        self.assertEqual(naive_open, known_open.replace(tzinfo=None))
        self.assertEqual(naive_open.hour, 14)
        self.assertEqual(naive_open.minute, 30)
        self.assertEqual(naive_open.second, 0)

    def test_read_parquet_returns_utc_aware_timestamps(self) -> None:
        """read_parquet() must return timestamp[us, tz=UTC] columns.

        Physical schema remains timestamp[us] without timezone (invariant 3),
        but the public function restores UTC tz metadata (invariant 1, 5).
        """
        known_open = datetime.datetime(2024, 6, 15, 14, 30, 0, tzinfo=_UTC)
        known_close = known_open + datetime.timedelta(hours=1)
        rows = [
            ohlcv_row_from_dict(
                {
                    "symbol": "BTC/USDT:USDT",
                    "open_utc": known_open,
                    "close_utc": known_close,
                    "tf_minutes": 60,
                    "open": 45000.0,
                    "high": 45100.0,
                    "low": 44900.0,
                    "close": 45050.0,
                    "volume": 10.5,
                    "quote_volume": 472500.0,
                    "trade_count": 100,
                }
            )
        ]
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        # Physical schema: timezone-naive timestamp[us]
        physical_schema = pq.read_schema(result["partition_path"])
        open_field = physical_schema.field("open_utc")
        close_field = physical_schema.field("close_utc")
        self.assertEqual(open_field.type, pa.timestamp("us"))
        self.assertEqual(close_field.type, pa.timestamp("us"))
        self.assertIsNone(open_field.type.tz)
        self.assertIsNone(close_field.type.tz)

        # Public read_parquet(): timezone-aware UTC timestamp[us, tz=UTC]
        table = read_parquet(result["partition_path"])
        open_col = table.column("open_utc")
        close_col = table.column("close_utc")
        self.assertEqual(open_col.type, pa.timestamp("us", tz="UTC"))
        self.assertEqual(close_col.type, pa.timestamp("us", tz="UTC"))

        # Cast back to naive to compare values without zoneinfo resolution
        py_open = open_col.cast(pa.timestamp("us")).to_pylist()[0]
        py_close = close_col.cast(pa.timestamp("us")).to_pylist()[0]
        self.assertEqual(py_open, known_open.replace(tzinfo=None))
        self.assertEqual(py_close, known_close.replace(tzinfo=None))

    def test_utc_instant_preserved_across_parquet(self) -> None:
        """UTC instant must be preserved across Parquet write/read boundary.

        Timestamps are stored as naive UTC in Parquet (Windows compatibility).
        Reading back must yield the exact same UTC instant; the caller is
        responsible for re-attaching UTC tzinfo.
        """
        known_open = datetime.datetime(2024, 6, 15, 14, 30, 0, tzinfo=_UTC)
        known_close = known_open + datetime.timedelta(hours=1)
        rows = [
            ohlcv_row_from_dict(
                {
                    "symbol": "BTC/USDT:USDT",
                    "open_utc": known_open,
                    "close_utc": known_close,
                    "tf_minutes": 60,
                    "open": 45000.0,
                    "high": 45100.0,
                    "low": 44900.0,
                    "close": 45050.0,
                    "volume": 10.5,
                    "quote_volume": 472500.0,
                    "trade_count": 100,
                }
            )
        ]
        result = store_ohlcv(rows, "BTC/USDT:USDT", 60)

        from vexora.data.storage import read_parquet

        table = read_parquet(result["partition_path"])
        open_col = table.column("open_utc")
        # Verify UTC tz metadata is restored at the Arrow level
        self.assertEqual(open_col.type, pa.timestamp("us", tz="UTC"))
        # Cast back to naive to compare values without zoneinfo resolution
        naive_open = open_col.cast(pa.timestamp("us")).to_pylist()[0]
        self.assertEqual(naive_open, known_open.replace(tzinfo=None))
        self.assertEqual(naive_open.hour, 14)
        self.assertEqual(naive_open.minute, 30)
        self.assertEqual(naive_open.second, 0)


if __name__ == "__main__":
    unittest.main()
