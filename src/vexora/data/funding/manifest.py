"""Funding rate dataset manifests with SHA-256 content addressing.

Phase 1.0 — Task 1.8: Funding Rate Data & Backtest Accounting.

- content_sha256: SHA-256 of the canonical logical data serialization.
- dataset_id: derived from symbol + date range + content_sha256.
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

from vexora.data.funding.contracts import FundingRateEvent
from vexora.data.errors import ManifestError
from vexora.data.symbols import sanitize_symbol_for_path


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent.parent.parent


def _manifests_root() -> pathlib.Path:
    return _repo_root() / "data" / "manifests"


def _manifest_path(symbol: str, version: str) -> pathlib.Path:
    safe_symbol = sanitize_symbol_for_path(symbol)
    return _manifests_root() / safe_symbol / "funding" / f"v={version}" / "manifest.json"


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


def compute_funding_content_sha256(rows: list[FundingRateEvent]) -> str:
    """Compute the SHA-256 of the canonical logical funding data.

    Canonical serialization:
    1. Sort rows by funding_time_utc ascending.
    2. For each row, serialize:
       canonical_symbol|exchange_symbol|funding_time_utc_iso|funding_rate|mark_price|rate_type
    3. Hash with SHA-256.
    """
    sorted_rows = sorted(rows, key=lambda r: r.funding_time_utc)

    parts: list[str] = []
    for row in sorted_rows:
        parts.append(
            f"{row.canonical_symbol}|{row.exchange_symbol}|"
            f"{_iso_utc(row.funding_time_utc)}|{row.funding_rate!r}|"
            f"{row.mark_price!r}|{row.rate_type or ''}"
        )

    canonical = "\n".join(parts).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def compute_funding_dataset_id(
    symbol: str,
    first_funding_time_utc: datetime.datetime,
    last_funding_time_utc: datetime.datetime,
    content_sha256: str,
) -> str:
    """Compute a deterministic dataset_id from funding content.

    Derived from: symbol + date range + content_sha256.
    """
    h = hashlib.sha256()
    h.update(symbol.encode("utf-8"))
    h.update(b"|")
    h.update("funding".encode("utf-8"))
    h.update(b"|")
    h.update(_iso_utc(first_funding_time_utc).encode("utf-8"))
    h.update(b"|")
    h.update(_iso_utc(last_funding_time_utc).encode("utf-8"))
    h.update(b"|")
    h.update(content_sha256.encode("utf-8"))
    return h.hexdigest()


def write_funding_manifest(
    *,
    symbol: str,
    rows: list[FundingRateEvent],
    file_sha256: str,
    content_sha256: str,
    version: str,
    provenance: dict | None = None,
    created_utc: datetime.datetime | None = None,
) -> dict:
    """Write a funding dataset manifest JSON file.

    Returns the manifest data that was written.

    Raises ManifestError if the manifest already exists (no-clobber).
    """
    if not rows:
        raise ManifestError("Cannot write manifest for an empty row set.")

    manifest_path = _manifest_path(symbol, version)

    if manifest_path.exists():
        raise ManifestError(
            f"Manifest already exists, will not overwrite: {manifest_path}"
        )

    sorted_rows = sorted(rows, key=lambda r: r.funding_time_utc)
    first_time = sorted_rows[0].funding_time_utc
    last_time = sorted_rows[-1].funding_time_utc

    dataset_id = compute_funding_dataset_id(
        symbol=symbol,
        first_funding_time_utc=first_time,
        last_funding_time_utc=last_time,
        content_sha256=content_sha256,
    )

    if created_utc is None:
        from vexora.data.timestamps import utc_now

        created_utc = utc_now()

    if provenance is None:
        provenance = {
            "source": "synthetic",
            "retrieved_utc": _iso_utc(created_utc),
        }

    manifest = {
        "schema_version": "vexora.funding.manifest.v1",
        "dataset_id": dataset_id,
        "symbol": symbol,
        "data_type": "funding_rate",
        "row_count": len(rows),
        "first_funding_time_utc": _iso_utc(first_time),
        "last_funding_time_utc": _iso_utc(last_time),
        "file_sha256": file_sha256,
        "content_sha256": content_sha256,
        "created_utc": _iso_utc(created_utc),
        "provenance": provenance,
    }

    _atomic_write_json(manifest_path, manifest)
    return manifest


def read_funding_manifest(manifest_path: pathlib.Path | str) -> dict:
    """Read and return a funding manifest JSON file."""
    path = pathlib.Path(manifest_path)
    if not path.exists():
        raise ManifestError(f"Funding manifest not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


__all__: list[str] = [
    "compute_funding_content_sha256",
    "compute_funding_dataset_id",
    "write_funding_manifest",
    "read_funding_manifest",
]
