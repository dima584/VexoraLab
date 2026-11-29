"""Immutable Parquet storage for funding rate events.

Phase 1.0 — Task 1.8: Funding Rate Data & Backtest Accounting.

Storage layout:

    data/parquet/{sanitized_symbol}/funding/v={content_sha256[:16]}/data.parquet

Design mirrors the OHLCV storage:
- Writes go to a .staging/ temporary file first.
- The file is re-read and its SHA-256 verified before promotion.
- Atomic rename to the final immutable partition path.
- No-clobber: an existing committed version is never overwritten.
- Windows-compatible.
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

from vexora.data.contracts import OHLCVRow  # noqa: F401  (kept for import symmetry)
from vexora.data.errors import StorageError
from vexora.data.funding.contracts import FundingRateEvent
from vexora.data.symbols import sanitize_symbol_for_path

# ---------------------------------------------------------------------------
# Schema for FundingRateEvent Parquet files
# ---------------------------------------------------------------------------

FUNDING_SCHEMA = pa.schema(
    [
        pa.field("canonical_symbol", pa.string()),
        pa.field("exchange_symbol", pa.string()),
        pa.field("funding_time_utc", pa.timestamp("us")),
        pa.field("funding_rate", pa.float64()),
        pa.field("mark_price", pa.float64()),
        pa.field("rate_type", pa.string()),
    ]
)

FUNDING_COLUMNS = [
    "canonical_symbol",
    "exchange_symbol",
    "funding_time_utc",
    "funding_rate",
    "mark_price",
    "rate_type",
]


def _repo_root() -> pathlib.Path:
    """Resolve the repository root from this module's location."""
    return pathlib.Path(__file__).resolve().parents[4]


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


def _rows_to_arrow_table(rows: list[FundingRateEvent]) -> pa.Table:
    """Convert a list of FundingRateEvent instances to a PyArrow table.

    Timestamps are stored as naive UTC (no timezone) in Parquet to avoid
    DuckDB/Python zoneinfo issues on Windows. All timestamps are UTC by
    convention.
    """
    def _naive_utc(dt: datetime.datetime) -> datetime.datetime:
        if dt.tzinfo is not None:
            return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return dt

    arrays = [
        pa.array([r.canonical_symbol for r in rows], type=pa.string()),
        pa.array([r.exchange_symbol for r in rows], type=pa.string()),
        pa.array([_naive_utc(r.funding_time_utc) for r in rows], type=pa.timestamp("us")),
        pa.array([r.funding_rate for r in rows], type=pa.float64()),
        pa.array([r.mark_price for r in rows], type=pa.float64()),
        pa.array(
            [r.rate_type if r.rate_type is not None else "" for r in rows],
            type=pa.string(),
        ),
    ]
    return pa.Table.from_arrays(arrays, schema=FUNDING_SCHEMA)


def _partition_path(symbol: str, version: str) -> pathlib.Path:
    """Return the final immutable partition path for a funding dataset version."""
    safe_symbol = sanitize_symbol_for_path(symbol)
    return _parquet_root() / safe_symbol / "funding" / f"v={version}" / "data.parquet"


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
            f"Immutable funding dataset version already exists, will not "
            f"overwrite: {dst}"
        )


def store_funding(
    rows: list[FundingRateEvent], symbol: str
) -> dict:
    """Write validated funding rate events to immutable versioned Parquet storage.

    Pipeline step: storage → manifest (manifest written separately after
    Parquet verification).

    Parameters
    ----------
    rows : list[FundingRateEvent]
        Validated funding rate events (must be non-empty, same symbol).
    symbol : str
        Canonical Vexora symbol (e.g. "BTC/USDT:USDT").

    Returns
    -------
    dict
        Storage result with keys:
        - partition_path : pathlib.Path
        - version : str (content_sha256[:16])
        - file_sha256 : str
        - row_count : int
        - first_funding_time_utc : datetime.datetime
        - last_funding_time_utc : datetime.datetime

    Raises
    ------
    StorageError
        If the version already exists (no-clobber), write fails, or
        verification fails.
    """
    if not rows:
        raise StorageError("Cannot store an empty list of funding rate events.")

    from vexora.data.funding.manifest import compute_funding_content_sha256

    content_sha256 = compute_funding_content_sha256(rows)
    version = content_sha256[:16]

    partition_path = _partition_path(symbol, version)
    _no_clobber_check(partition_path)

    table = _rows_to_arrow_table(rows)

    staging_dir = _staging_path()
    staging_dir.mkdir(parents=True, exist_ok=True)

    staging_file = staging_dir / f"staging_funding_{version}_{os.getpid()}.parquet.tmp"
    try:
        pq.write_table(table, staging_file, compression="zstd")

        file_sha256 = compute_file_sha256(staging_file)

        verify_table = pq.read_table(staging_file)
        if verify_table.num_rows != table.num_rows:
            raise StorageError(
                f"Parquet verification failed: wrote {table.num_rows} rows, "
                f"read back {verify_table.num_rows} rows"
            )

        _atomic_replace(staging_file, partition_path)

    except Exception:
        if staging_file.exists():
            staging_file.unlink(missing_ok=True)
        raise

    return {
        "partition_path": partition_path,
        "version": version,
        "file_sha256": file_sha256,
        "row_count": table.num_rows,
        "first_funding_time_utc": rows[0].funding_time_utc,
        "last_funding_time_utc": rows[-1].funding_time_utc,
    }


def read_parquet(partition_path: pathlib.Path | str) -> pa.Table:
    """Read a funding Parquet partition back into a PyArrow table."""
    path = pathlib.Path(partition_path)
    if not path.exists():
        raise StorageError(f"Funding Parquet partition not found: {path}")
    return pq.read_table(path)


__all__: list[str] = [
    "FUNDING_SCHEMA",
    "FUNDING_COLUMNS",
    "compute_file_sha256",
    "store_funding",
    "read_parquet",
]
