"""Dataset manifests with SHA-256 content addressing.

Per docs/architecture.md:

- content_sha256: SHA-256 of the canonical logical data serialization.
- dataset_id: derived from symbol + timeframe + date range + content_sha256.
- file_sha256: SHA-256 of the physical Parquet file bytes.
- Manifests are written LAST (manifest-last commit semantics).
- An existing committed manifest must never be overwritten.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib

from .contracts import OHLCVRow
from .errors import ManifestError
from .symbols import sanitize_symbol_for_path


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent.parent.parent


def _manifests_root() -> pathlib.Path:
    return _repo_root() / "data" / "manifests"


def _manifest_path(symbol: str, tf_minutes: int, version: str) -> pathlib.Path:
    safe_symbol = sanitize_symbol_for_path(symbol)
    return _manifests_root() / safe_symbol / str(tf_minutes) / f"v={version}" / "manifest.json"


def _atomic_write_json(path: pathlib.Path, data: dict) -> None:
    """Write JSON to a staging file, then atomically rename to target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_suffix(".json.tmp")
    try:
        with open(staging, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True, default=_json_default)
            f.write("\n")
        os.replace(staging, path)
    except Exception:
        if staging.exists():
            staging.unlink(missing_ok=True)
        raise


def _json_default(obj):
    if isinstance(obj, datetime.datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _iso_utc(dt: datetime.datetime) -> str:
    """Format a datetime as ISO-8601 with UTC offset."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc).isoformat()


def compute_content_sha256(rows: list[OHLCVRow]) -> str:
    """Compute the SHA-256 of the canonical logical data representation.

    Canonical serialization (per docs/architecture.md section 6.3):
    1. Sort rows by open_utc ascending.
    2. For each row, serialize to canonical bytes:
       symbol|open_utc_iso|open|high|low|close|volume|quote_volume|trade_count
       using float/Decimal string representation (no trailing zeros stripped).
    3. Hash the concatenated byte sequence with SHA-256.
    """
    sorted_rows = sorted(rows, key=lambda r: r.open_utc)

    parts: list[str] = []
    for row in sorted_rows:
        # Format floats using repr to preserve full precision (no trailing zero stripping)
        parts.append(
            f"{row.symbol}|{_iso_utc(row.open_utc)}|{row.open!r}|{row.high!r}|"
            f"{row.low!r}|{row.close!r}|{row.volume!r}|{row.quote_volume!r}|"
            f"{row.trade_count}"
        )

    canonical = "\n".join(parts).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def compute_dataset_id(
    symbol: str,
    tf_minutes: int,
    first_open_utc: datetime.datetime,
    last_open_utc: datetime.datetime,
    content_sha256: str,
) -> str:
    """Compute a deterministic dataset_id from logical content.

    Derived from: symbol + timeframe + date range + content_sha256.
    Independent of physical Parquet encoding, filesystem path, compression,
    or row group size.
    """
    h = hashlib.sha256()
    h.update(symbol.encode("utf-8"))
    h.update(b"|")
    h.update(str(tf_minutes).encode("utf-8"))
    h.update(b"|")
    h.update(_iso_utc(first_open_utc).encode("utf-8"))
    h.update(b"|")
    h.update(_iso_utc(last_open_utc).encode("utf-8"))
    h.update(b"|")
    h.update(content_sha256.encode("utf-8"))
    return h.hexdigest()


def write_manifest(
    *,
    symbol: str,
    tf_minutes: int,
    rows: list[OHLCVRow],
    file_sha256: str,
    content_sha256: str,
    version: str,
    provenance: dict | None = None,
    created_utc: datetime.datetime | None = None,
) -> dict:
    """Write a dataset manifest JSON file (manifest-last commit semantics).

    Parameters
    ----------
    symbol : str
        Canonical Vexora symbol.
    tf_minutes : int
        Timeframe in minutes.
    rows : list[OHLCVRow]
        The stored OHLCV rows (used for row count and time range).
    file_sha256 : str
        SHA-256 of the physical Parquet file bytes.
    content_sha256 : str
        SHA-256 of the canonical logical data.
    version : str
        content_sha256[:16] — the partition version.
    provenance : dict | None
        Optional provenance metadata (e.g. source, retrieved_utc).
    created_utc : datetime.datetime | None
        Manifest creation timestamp. Defaults to current UTC.

    Returns
    -------
    dict
        The manifest data that was written.

    Raises
    ------
    ManifestError
        If the manifest already exists (no-clobber).
    """
    if not rows:
        raise ManifestError("Cannot write manifest for an empty row set.")

    manifest_path = _manifest_path(symbol, tf_minutes, version)

    # No-clobber: existing committed manifest must never be overwritten
    if manifest_path.exists():
        raise ManifestError(
            f"Manifest already exists, will not overwrite: {manifest_path}"
        )

    sorted_rows = sorted(rows, key=lambda r: r.open_utc)
    first_open = sorted_rows[0].open_utc
    last_close = sorted_rows[-1].close_utc

    dataset_id = compute_dataset_id(
        symbol=symbol,
        tf_minutes=tf_minutes,
        first_open_utc=first_open,
        last_open_utc=last_close,
        content_sha256=content_sha256,
    )

    if created_utc is None:
        from .timestamps import utc_now

        created_utc = utc_now()

    if provenance is None:
        provenance = {
            "source": "synthetic",
            "retrieved_utc": _iso_utc(created_utc),
        }

    manifest = {
        "schema_version": "vexora.manifest.v1",
        "dataset_id": dataset_id,
        "symbol": symbol,
        "exchange_base_unit": _get_exchange_base_unit(symbol),
        "tf_minutes": tf_minutes,
        "row_count": len(rows),
        "first_open_utc": _iso_utc(first_open),
        "last_open_utc": _iso_utc(last_close),
        "file_sha256": file_sha256,
        "content_sha256": content_sha256,
        "created_utc": _iso_utc(created_utc),
        "provenance": provenance,
    }

    _atomic_write_json(manifest_path, manifest)
    return manifest


def _get_exchange_base_unit(symbol: str) -> str:
    """Look up exchange_base_unit for a known symbol."""
    from .symbols import get_instrument

    return get_instrument(symbol).exchange_base_unit


def read_manifest(manifest_path: pathlib.Path | str) -> dict:
    """Read and return a manifest JSON file."""
    path = pathlib.Path(manifest_path)
    if not path.exists():
        raise ManifestError(f"Manifest not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


__all__: list[str] = [
    "compute_content_sha256",
    "compute_dataset_id",
    "write_manifest",
    "read_manifest",
]
