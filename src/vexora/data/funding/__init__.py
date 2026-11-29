"""Funding rate data pipeline for Binance USD-M Futures.

Phase 1.0 — Task 1.8: Funding Rate Data & Backtest Accounting.

Public API
----------
Client: FundingRateClient, ms_to_utc, utc_to_ms
Contract: FundingRateEvent
Storage: store_funding, read_parquet
Manifest: compute_funding_content_sha256, compute_funding_dataset_id,
        write_funding_manifest, read_funding_manifest
Pipeline: FundingIngestionPipeline, FundingIngestionResult
Errors: FundingRateError, FundingClientError, FundingRateLimitError,
        FundingIPBanError, FundingSymbolError, FundingValidationError,
        FundingStorageError, FundingManifestError, FundingCatalogError
"""

from __future__ import annotations

from .client import FundingRateClient, ms_to_utc, utc_to_ms
from .contracts import FundingRateEvent
from .errors import (
    FundingCatalogError,
    FundingClientError,
    FundingIPBanError,
    FundingManifestError,
    FundingRateError,
    FundingRateLimitError,
    FundingStorageError,
    FundingSymbolError,
    FundingValidationError,
)
from .manifest import (
    compute_funding_content_sha256,
    compute_funding_dataset_id,
    read_funding_manifest,
    write_funding_manifest,
)
from .pipeline import FundingIngestionPipeline, FundingIngestionResult
from .storage import FUNDING_COLUMNS, FUNDING_SCHEMA, compute_file_sha256, read_parquet, store_funding

__all__: list[str] = [
    "FundingRateClient",
    "ms_to_utc",
    "utc_to_ms",
    "FundingRateEvent",
    "store_funding",
    "read_parquet",
    "FUNDING_SCHEMA",
    "FUNDING_COLUMNS",
    "compute_file_sha256",
    "compute_funding_content_sha256",
    "compute_funding_dataset_id",
    "write_funding_manifest",
    "read_funding_manifest",
    "FundingIngestionPipeline",
    "FundingIngestionResult",
    "FundingRateError",
    "FundingClientError",
    "FundingRateLimitError",
    "FundingIPBanError",
    "FundingSymbolError",
    "FundingValidationError",
    "FundingStorageError",
    "FundingManifestError",
    "FundingCatalogError",
]
