"""Unit tests for vexora.data.funding.storage — Funding rate Parquet storage.

Tests immutable Parquet storage for funding rate events with a patched
repository root so no real ``data/`` directory is touched.
"""

from __future__ import annotations

import datetime
import pathlib
import shutil
import tempfile
import unittest
from unittest.mock import patch

from vexora.data.funding.contracts import FundingRateEvent
from vexora.data.funding.storage import store_funding, read_parquet
from vexora.data.timestamps import ensure_utc

_UTC = datetime.timezone.utc
_SYMBOL = "BTC/USDT:USDT"


def _make_event(
    hour: int,
    funding_rate: float = 0.0001,
    mark_price: float = 100000.0,
    rate_type: str | None = "PRECISE",
) -> FundingRateEvent:
    return FundingRateEvent(
        canonical_symbol=_SYMBOL,
        exchange_symbol="BTCUSDT",
        funding_time_utc=datetime.datetime(
            2024, 1, 15, hour, 0, 0, tzinfo=_UTC
        ),
        funding_rate=funding_rate,
        mark_price=mark_price,
        rate_type=rate_type,
    )


class TestFundingStorage(unittest.TestCase):
    """Tests for funding rate Parquet storage."""

    def setUp(self) -> None:
        self.temp_root = pathlib.Path(tempfile.mkdtemp(prefix="vexora_funding_"))
        self.storage_patcher = patch(
            "vexora.data.funding.storage._repo_root", return_value=self.temp_root
        )
        self.storage_patcher.start()

    def tearDown(self) -> None:
        self.storage_patcher.stop()
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_store_and_read_funding(self) -> None:
        events = [
            _make_event(0, 0.0001, 100000.0, "PRECISE"),
            _make_event(8, -0.0002, 100100.0, "PRECISE"),
            _make_event(16, 0.00015, 99900.0, None),
        ]

        result = store_funding(events, _SYMBOL)

        self.assertEqual(result["row_count"], 3)
        self.assertEqual(len(result["version"]), 16)  # content_sha256[:16]
        self.assertEqual(len(result["file_sha256"]), 64)  # SHA-256 hex
        self.assertEqual(result["first_funding_time_utc"], events[0].funding_time_utc)
        self.assertEqual(result["last_funding_time_utc"], events[-1].funding_time_utc)
        self.assertTrue(pathlib.Path(result["partition_path"]).exists())

        # Read back and verify
        table = read_parquet(result["partition_path"])
        self.assertEqual(table.num_rows, 3)
        self.assertEqual(table.column("canonical_symbol").to_pylist(), [_SYMBOL, _SYMBOL, _SYMBOL])
        self.assertEqual(table.column("funding_rate").to_pylist(), [0.0001, -0.0002, 0.00015])
        self.assertEqual(table.column("mark_price").to_pylist(), [100000.0, 100100.0, 99900.0])
        # rate_type None stored as empty string
        self.assertEqual(table.column("rate_type").to_pylist(), ["PRECISE", "PRECISE", ""])

    def test_no_clobber_on_same_version(self) -> None:
        """Re-storing the same content raises StorageError (no-clobber)."""
        events = [
            _make_event(0, 0.0001, 100000.0, "PRECISE"),
        ]

        store_funding(events, _SYMBOL)
        with self.assertRaises(__import__("vexora.data.errors", fromlist=["StorageError"]).StorageError):
            store_funding(events, _SYMBOL)

    def test_empty_events_raises(self) -> None:
        """Storing an empty list raises StorageError."""
        with self.assertRaises(__import__("vexora.data.errors", fromlist=["StorageError"]).StorageError):
            store_funding([], _SYMBOL)

    def test_read_nonexistent_partition(self) -> None:
        """Reading a nonexistent partition raises StorageError."""
        with self.assertRaises(__import__("vexora.data.errors", fromlist=["StorageError"]).StorageError):
            read_parquet(pathlib.Path("/nonexistent/path/data.parquet"))


if __name__ == "__main__":
    unittest.main()
