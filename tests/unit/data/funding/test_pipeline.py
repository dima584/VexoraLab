"""Unit tests for vexora.data.funding.pipeline — Funding rate ingestion pipeline.

Tests use a mocked FundingRateClient and patched data root.
"""

from __future__ import annotations

import datetime
import json
import pathlib
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from vexora.data.catalog import DatasetCatalog
from vexora.data.funding.client import FundingRateClient, ms_to_utc, utc_to_ms
from vexora.data.funding.contracts import FundingRateEvent
from vexora.data.funding.pipeline import (
    FundingIngestionPipeline,
    FundingIngestionResult,
)
from vexora.data.funding.errors import (
    FundingClientError,
    FundingValidationError,
)
from vexora.data.timestamps import ensure_utc

_UTC = datetime.timezone.utc
_SYMBOL = "BTC/USDT:USDT"


def _make_funding_event_dict(
    funding_time_ms: int,
    funding_rate: float = 0.0001,
    mark_price: float = 100000.0,
    rate_type: str | None = "PRECISE",
) -> dict:
    return {
        "exchange_symbol": "BTCUSDT",
        "funding_rate": funding_rate,
        "funding_time_ms": funding_time_ms,
        "mark_price": mark_price,
        "rate_type": rate_type,
    }


def _start_of_hour_ms(hour: int) -> int:
    """Epoch ms for 2024-01-15 {hour}:00 UTC."""
    dt = datetime.datetime(2024, 1, 15, hour, 0, 0, tzinfo=_UTC)
    epoch = datetime.datetime(1970, 1, 1, tzinfo=_UTC)
    delta = dt - epoch
    return delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000


class TestFundingPipeline(unittest.TestCase):
    """End-to-end pipeline tests with mocked client and patched data root."""

    def setUp(self) -> None:
        self.temp_root = pathlib.Path(tempfile.mkdtemp(prefix="vexora_funding_pipe_"))
        self.storage_patcher = patch(
            "vexora.data.funding.storage._repo_root", return_value=self.temp_root
        )
        self.manifest_patcher = patch(
            "vexora.data.funding.manifest._repo_root", return_value=self.temp_root
        )
        self.catalog_patcher = patch(
            "vexora.data.catalog._repo_root", return_value=self.temp_root
        )
        self.storage_patcher.start()
        self.manifest_patcher.start()
        self.catalog_patcher.start()

        self.server_time = datetime.datetime(2024, 1, 15, 23, 0, 0, tzinfo=_UTC)

    def tearDown(self) -> None:
        self.storage_patcher.stop()
        self.manifest_patcher.stop()
        self.catalog_patcher.stop()
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def _make_client_mock(
        self, events_pages: list[list[dict]]
    ):
        """Return a context manager with a mocked FundingRateClient."""
        page_index = {"n": 0}

        def _funding_rates(
            symbol: str,
            start_time_ms: int | None = None,
            end_time_ms: int | None = None,
            limit: int = 1000,
        ):
            if len(events_pages) == 1:
                return events_pages[0]
            idx = page_index["n"]
            page_index["n"] += 1
            if idx < len(events_pages):
                return events_pages[idx]
            return []

        client = MagicMock(spec=FundingRateClient)
        client.funding_rates.side_effect = _funding_rates
        client.server_time.return_value = self.server_time

        class _Ctx:
            def __enter__(self):
                return client

            def __exit__(self, *exc):
                return False

        return _Ctx()

    def test_end_to_end_funding_ingestion(self) -> None:
        """Full flow: mocked API → Parquet → manifest → DuckDB catalog."""
        base_ms = _start_of_hour_ms(0)
        # 3 funding events at 8-hour intervals
        pages = [[
            _make_funding_event_dict(base_ms + 0 * 8 * 3_600_000, 0.0001, 100000.0),
            _make_funding_event_dict(base_ms + 1 * 8 * 3_600_000, -0.0002, 100100.0),
            _make_funding_event_dict(base_ms + 2 * 8 * 3_600_000, 0.00015, 99900.0),
        ]]

        with self._make_client_mock(pages) as client:
            pipeline = FundingIngestionPipeline(
                client=client, server_time=self.server_time
            )

            start = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 23, 0, 0, tzinfo=_UTC)

            result = pipeline.ingest(
                symbol=_SYMBOL, start_utc=start, end_utc=end,
            )

        self.assertEqual(result.row_count, 3)
        self.assertEqual(result.symbol, _SYMBOL)
        self.assertEqual(result.exchange_symbol, "BTCUSDT")
        self.assertIsNotNone(result.dataset_id)
        self.assertEqual(len(result.dataset_id), 64)  # SHA-256 hex
        self.assertEqual(result.first_funding_time_utc, start)
        self.assertEqual(
            result.last_funding_time_utc,
            datetime.datetime(2024, 1, 15, 16, 0, 0, tzinfo=_UTC),
        )

        # Catalog registration
        catalog = DatasetCatalog()
        try:
            datasets = catalog.list_funding_datasets()
            self.assertEqual(len(datasets), 1)
            self.assertEqual(datasets[0]["dataset_id"], result.dataset_id)

            # Query by dataset_id
            qrows = catalog.query_funding(_SYMBOL, dataset_id=result.dataset_id)
            self.assertEqual(len(qrows), 3)
            self.assertEqual(qrows[0]["funding_rate"], 0.0001)
            self.assertEqual(qrows[1]["funding_rate"], -0.0002)
            self.assertEqual(qrows[2]["funding_rate"], 0.00015)
        finally:
            catalog.close()

    def test_duplicate_funding_time_rejected(self) -> None:
        """Duplicate funding_time_ms raises FundingValidationError."""
        base_ms = _start_of_hour_ms(0)
        pages = [[
            _make_funding_event_dict(base_ms, 0.0001, 100000.0),
            _make_funding_event_dict(base_ms, -0.0002, 100100.0),  # duplicate time
        ]]

        with self._make_client_mock(pages) as client:
            pipeline = FundingIngestionPipeline(
                client=client, server_time=self.server_time
            )
            start = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 23, 0, 0, tzinfo=_UTC)
            with self.assertRaises(FundingValidationError):
                pipeline.ingest(symbol=_SYMBOL, start_utc=start, end_utc=end)

    def test_no_data_raises(self) -> None:
        """Empty funding response raises FundingClientError."""
        with self._make_client_mock([[]]) as client:
            pipeline = FundingIngestionPipeline(
                client=client, server_time=self.server_time
            )
            start = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC)
            with self.assertRaises(FundingClientError):
                pipeline.ingest(symbol=_SYMBOL, start_utc=start, end_utc=end)

    def test_invalid_range_raises(self) -> None:
        """start_utc >= end_utc raises FundingClientError."""
        with self._make_client_mock([[]]) as client:
            pipeline = FundingIngestionPipeline(
                client=client, server_time=self.server_time
            )
            start = datetime.datetime(2024, 1, 15, 2, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
            with self.assertRaises(FundingClientError):
                pipeline.ingest(symbol=_SYMBOL, start_utc=start, end_utc=end)

    def test_unsupported_symbol(self) -> None:
        """Unsupported Vexora symbol raises FundingClientError."""
        with self._make_client_mock([[]]) as client:
            pipeline = FundingIngestionPipeline(
                client=client, server_time=self.server_time
            )
            start = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 1, 0, 0, tzinfo=_UTC)
            with self.assertRaises(FundingClientError):
                pipeline.ingest(symbol="UNKNOWN/USDT:USDT", start_utc=start, end_utc=end)

    def test_end_boundary_exclusive(self) -> None:
        """Events at end_utc are excluded (exclusive upper bound)."""
        base_ms = _start_of_hour_ms(0)
        # Event at exactly end_utc should be excluded
        pages = [[
            _make_funding_event_dict(base_ms, 0.0001, 100000.0),
            _make_funding_event_dict(base_ms + 24 * 3_600_000, -0.0002, 100100.0),
        ]]

        with self._make_client_mock(pages) as client:
            pipeline = FundingIngestionPipeline(
                client=client, server_time=self.server_time
            )
            start = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
            end = datetime.datetime(2024, 1, 15, 23, 0, 0, tzinfo=_UTC)  # exclusive
            result = pipeline.ingest(symbol=_SYMBOL, start_utc=start, end_utc=end)

        # Only the first event (at 00:00) is within [00:00, 24:00)
        self.assertEqual(result.row_count, 1)


if __name__ == "__main__":
    unittest.main()
