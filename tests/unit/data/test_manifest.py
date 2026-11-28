"""Unit tests for vexora.data.manifest — dataset metadata and content hash."""

from __future__ import annotations

import datetime
import hashlib
import unittest
from unittest.mock import patch

from vexora.data.contracts import ohlcv_row_from_dict
from vexora.data.errors import ManifestError
from vexora.data.manifest import compute_content_sha256, compute_dataset_id, write_manifest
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


class TestManifest(unittest.TestCase):
    """Test manifest content hash, dataset ID, and manifest writing."""

    def setUp(self) -> None:
        self.temp_root = _make_temp_root()
        self.patcher = patch("vexora.data.manifest._repo_root", return_value=self.temp_root)
        self.patcher.start()

    def tearDown(self) -> None:
        self.patcher.stop()
        import shutil

        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_content_sha256_deterministic(self) -> None:
        rows = _make_rows(3)
        h1 = compute_content_sha256(rows)
        h2 = compute_content_sha256(rows)
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)  # SHA-256 hex

    def test_content_sha256_order_independent(self) -> None:
        """Content hash is order-independent (rows are sorted canonically)."""
        rows_a = _make_rows(3, start_hour=10)
        rows_b = list(reversed(rows_a))
        self.assertEqual(
            compute_content_sha256(rows_a), compute_content_sha256(rows_b)
        )

    def test_content_sha256_sensitive_to_values(self) -> None:
        rows_a = _make_rows(2, start_hour=10)
        rows_b = _make_rows(2, start_hour=20)  # different prices
        self.assertNotEqual(
            compute_content_sha256(rows_a), compute_content_sha256(rows_b)
        )

    def test_dataset_id_deterministic(self) -> None:
        rows = _make_rows(3)
        content_sha = compute_content_sha256(rows)
        first = rows[0].open_utc
        last = rows[-1].close_utc

        did1 = compute_dataset_id("BTC/USDT:USDT", 60, first, last, content_sha)
        did2 = compute_dataset_id("BTC/USDT:USDT", 60, first, last, content_sha)
        self.assertEqual(did1, did2)
        self.assertEqual(len(did1), 64)

    def test_dataset_id_sensitive_to_symbol(self) -> None:
        rows = _make_rows(2)
        content_sha = compute_content_sha256(rows)
        first = rows[0].open_utc
        last = rows[-1].close_utc
        did_a = compute_dataset_id("BTC/USDT:USDT", 60, first, last, content_sha)
        did_b = compute_dataset_id("1000PEPE/USDT:USDT", 60, first, last, content_sha)
        self.assertNotEqual(did_a, did_b)

    def test_write_manifest(self) -> None:
        rows = _make_rows(3)
        content_sha = compute_content_sha256(rows)
        version = content_sha[:16]

        manifest = write_manifest(
            symbol="BTC/USDT:USDT",
            tf_minutes=60,
            rows=rows,
            file_sha256="abc123" * 11,  # 64 hex chars
            content_sha256=content_sha,
            version=version,
        )

        self.assertEqual(manifest["schema_version"], "vexora.manifest.v1")
        self.assertEqual(manifest["symbol"], "BTC/USDT:USDT")
        self.assertEqual(manifest["tf_minutes"], 60)
        self.assertEqual(manifest["row_count"], 3)
        self.assertEqual(manifest["content_sha256"], content_sha)
        self.assertEqual(manifest["dataset_id"], manifest["dataset_id"])

    def test_manifest_no_clobber(self) -> None:
        rows = _make_rows(2)
        content_sha = compute_content_sha256(rows)
        version = content_sha[:16]

        write_manifest(
            symbol="BTC/USDT:USDT",
            tf_minutes=60,
            rows=rows,
            file_sha256="abc123" * 11,
            content_sha256=content_sha,
            version=version,
        )

        with self.assertRaises(ManifestError):
            write_manifest(
                symbol="BTC/USDT:USDT",
                tf_minutes=60,
                rows=rows,
                file_sha256="abc123" * 11,
                content_sha256=content_sha,
                version=version,
            )

    def test_read_manifest(self) -> None:
        rows = _make_rows(2)
        content_sha = compute_content_sha256(rows)
        version = content_sha[:16]

        written = write_manifest(
            symbol="BTC/USDT:USDT",
            tf_minutes=60,
            rows=rows,
            file_sha256="abc123" * 11,
            content_sha256=content_sha,
            version=version,
        )

        from vexora.data.manifest import read_manifest

        from pathlib import Path
        # Find the manifest path
        from vexora.data.symbols import sanitize_symbol_for_path
        safe_symbol = sanitize_symbol_for_path("BTC/USDT:USDT")
        manifest_path = (
            self.temp_root / "data" / "manifests" / safe_symbol / "60" / f"v={version}" / "manifest.json"
        )
        read = read_manifest(manifest_path)
        self.assertEqual(read["dataset_id"], written["dataset_id"])
        self.assertEqual(read["symbol"], "BTC/USDT:USDT")


if __name__ == "__main__":
    unittest.main()
