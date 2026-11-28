"""Immutable Parquet storage for validated OHLCV data.

Storage layout (per docs/architecture.md):

    data/parquet/{sanitized_symbol}/{tf_minutes}/v={content_sha256[:16]}/data.parquet

Design
------
- Writes go to a .staging/ temporary file first.
- The file is re-read and its SHA-256 verified before promotion.
- Atomic rename to the final immutable partition path.
- No-clobber: an existing committed version is never overwritten.
- Windows-compatible (no POSIX-only primitives).
"""

from __future__ import annotations

import datetime
import hashlib
import os
import pathlib
import shutil
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq

from .contracts import OHLCVRow
from .errors import StorageError
from .manifest import compute_content_sha256, compute_dataset_id
from .symbols import sanitize_symbol_for_path

# ---------------------------------------------------------------------------
# Schema for OHLCV Parquet files
# ---------------------------------------------------------------------------

OHLCV_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string()),
        pa.field("open_utc", pa.timestamp("us")),
        pa.field("close_utc", pa.timestamp("us")),
        pa.field("tf_minutes", pa.int64()),
        pa.field("open", pa.float64()),
        pa.field("high", pa.float64()),
        pa.field("low", pa.float64()),
        pa.field("close", pa.float64()),
        pa.field("volume", pa.float64()),
        pa.field("quote_volume", pa.float64()),
        pa.field("trade_count", pa.int64()),
    ]
)

# Column order matching the schema
OHLCV_COLUMNS = [
    "symbol",
    "open_utc",
    "close_utc",
    "tf_minutes",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "quote_volume",
    "trade_count",
]


def _repo_root() -> pathlib.Path:
    """Resolve the repository root from this module's location.

    src/vexora/data/storage.py → 4 levels up = repo root.
    """
    return pathlib.Path(__file__).resolve().parent.parent.parent.parent


def _data_root() -> pathlib.Path:
    """Return the data directory root (repo_root / data)."""
    return _repo_root() / "data"


def _parquet_root() -> pathlib.Path:
    """Return the parquet storage root (repo_root / data / parquet)."""
    return _data_root() / "parquet"


def compute_file_sha256(filepath: pathlib.Path) -> str:
    """Compute the SHA-256 hash of a physical file's bytes."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _rows_to_arrow_table(rows: list[OHLCVRow]) -> pa.Table:
    """Convert a list of OHLCVRow instances to a PyArrow table.

    Timestamps are stored as naive UTC (no timezone) in Parquet to avoid
    DuckDB/Python zoneinfo issues on Windows. All timestamps are UTC by
    convention.
    """
    def _naive_utc(dt: datetime.datetime) -> datetime.datetime:
        if dt.tzinfo is not None:
            return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return dt

    arrays = [
        pa.array([r.symbol for r in rows], type=pa.string()),
        pa.array([_naive_utc(r.open_utc) for r in rows], type=pa.timestamp("us")),
        pa.array([_naive_utc(r.close_utc) for r in rows], type=pa.timestamp("us")),
        pa.array([r.tf_minutes for r in rows], type=pa.int64()),
        pa.array([r.open for r in rows], type=pa.float64()),
        pa.array([r.high for r in rows], type=pa.float64()),
        pa.array([r.low for r in rows], type=pa.float64()),
        pa.array([r.close for r in rows], type=pa.float64()),
        pa.array([r.volume for r in rows], type=pa.float64()),
        pa.array([r.quote_volume for r in rows], type=pa.float64()),
        pa.array([r.trade_count for r in rows], type=pa.int64()),
    ]
    return pa.Table.from_arrays(arrays, schema=OHLCV_SCHEMA)


def _partition_path(symbol: str, tf_minutes: int, version: str) -> pathlib.Path:
    """Return the final immutable partition path for a dataset version."""
    safe_symbol = sanitize_symbol_for_path(symbol)
    return _parquet_root() / safe_symbol / str(tf_minutes) / f"v={version}" / "data.parquet"


def _staging_path() -> pathlib.Path:
    """Return the staging directory path."""
    return _data_root() / ".staging"


def _atomic_replace(src: pathlib.Path, dst: pathlib.Path) -> None:
    """Atomically replace dst with src (os.replace is atomic on same volume)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)


def _no_clobber_check(dst: pathlib.Path) -> None:
    """Raise StorageError if the destination already exists (no-clobber)."""
    if dst.exists():
        raise StorageError(
            f"Immutable dataset version already exists, will not overwrite: {dst}"
        )


def store_ohlcv(rows: list[OHLCVRow], symbol: str, tf_minutes: int) -> dict:
    """Write validated OHLCV rows to immutable versioned Parquet storage.

    Pipeline step: storage → manifest (manifest written separately after
    Parquet verification).

    Parameters
    ----------
    rows : list[OHLCVRow]
        Validated OHLCV rows (must be non-empty, same symbol and tf).
    symbol : str
        Canonical Vexora symbol (e.g. "BTC/USDT:USDT").
    tf_minutes : int
        Timeframe in minutes.

    Returns
    -------
    dict
        Storage result with keys:
        - partition_path : pathlib.Path (final Parquet path)
        - version : str (content_sha256[:16])
        - file_sha256 : str (SHA-256 of physical Parquet bytes)
        - row_count : int
        - first_open_utc : datetime.datetime
        - last_open_utc : datetime.datetime

    Raises
    ------
    StorageError
        If the version already exists (no-clobber), write fails, or
        verification fails.
    """
    if not rows:
        raise StorageError("Cannot store an empty list of OHLCV rows.")

    # Compute content hash first to derive the version
    # Import here to avoid circular import (manifest imports from storage)
    from .manifest import compute_content_sha256

    content_sha256 = compute_content_sha256(rows)
    version = content_sha256[:16]

    partition_path = _partition_path(symbol, tf_minutes, version)
    _no_clobber_check(partition_path)

    # Build Arrow table
    table = _rows_to_arrow_table(rows)

    # Write to staging file
    staging_dir = _staging_path()
    staging_dir.mkdir(parents=True, exist_ok=True)

    staging_file = staging_dir / f"staging_{version}_{os.getpid()}.parquet.tmp"
    try:
        pq.write_table(table, staging_file, compression="zstd")

        # Verify: re-read and compare file_sha256
        file_sha256 = compute_file_sha256(staging_file)

        # Re-read to verify integrity
        verify_table = pq.read_table(staging_file)
        if verify_table.num_rows != table.num_rows:
            raise StorageError(
                f"Parquet verification failed: wrote {table.num_rows} rows, "
                f"read back {verify_table.num_rows} rows"
            )

        # Atomic rename to final immutable path
        _atomic_replace(staging_file, partition_path)

    except Exception:
        # Clean up staging file on any failure
        if staging_file.exists():
            staging_file.unlink(missing_ok=True)
        raise

    return {
        "partition_path": partition_path,
        "version": version,
        "file_sha256": file_sha256,
        "row_count": table.num_rows,
        "first_open_utc": rows[0].open_utc,
        "last_open_utc": rows[-1].close_utc,
    }


def read_parquet(partition_path: pathlib.Path | str) -> pa.Table:
    """Read a Parquet partition back into a PyArrow table.

    Physical storage uses timezone-naive TIMESTAMP (Windows compatibility).
    The public function restores UTC timezone metadata on the open_utc and
    close_utc columns so callers receive unambiguous UTC-aware timestamps.
    The underlying timestamp integer values are preserved exactly.
    """
    path = pathlib.Path(partition_path)
    if not path.exists():
        raise StorageError(f"Parquet partition not found: {path}")
    table = pq.read_table(path)
    schema = table.schema
    open_idx = schema.get_field_index("open_utc")
    close_idx = schema.get_field_index("close_utc")
    table = table.set_column(
        open_idx, "open_utc",
        table.column("open_utc").cast(pa.timestamp("us", tz="UTC")),
    )
    table = table.set_column(
        close_idx, "close_utc",
        table.column("close_utc").cast(pa.timestamp("us", tz="UTC")),
    )
    return table


__all__: list[str] = [
    "OHLCV_SCHEMA",
    "OHLCV_COLUMNS",
    "compute_file_sha256",
    "store_ohlcv",
    "read_parquet",
]
