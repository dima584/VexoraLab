"""Funding rate ingestion pipeline.

Phase 1.0 — Task 1.8: Funding Rate Data & Backtest Accounting.

Orchestrates:

    Binance REST client → pagination → validation → Parquet storage →
    manifest → DuckDB catalog registration.

Reuses the existing Data Layer patterns for funding rate data. No second
storage system. Public market data only — no API keys, no private endpoints,
no trading.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from vexora.data.catalog import DatasetCatalog
from vexora.data.funding.client import (
    FundingRateClient,
    ms_to_utc,
    utc_to_ms,
)
from vexora.data.funding.contracts import FundingRateEvent
from vexora.data.funding.manifest import (
    compute_funding_content_sha256,
    compute_funding_dataset_id,
    write_funding_manifest,
)
from vexora.data.funding.storage import store_funding
from vexora.data.symbols import get_instrument
from vexora.data.timestamps import ensure_utc, utc_now

from .errors import (
    FundingClientError,
    FundingStorageError,
    FundingValidationError,
)

_UTC = datetime.timezone.utc

# Canonical Vexora symbol <-> Binance exchange symbol mapping.
_BINANCE_TO_VEXORA: dict[str, str] = {
    "BTCUSDT": "BTC/USDT:USDT",
    "1000PEPEUSDT": "1000PEPE/USDT:USDT",
}

_VEXORA_TO_BINANCE: dict[str, str] = {
    v: k for k, v in _BINANCE_TO_VEXORA.items()
}


def _binance_to_vexora_symbol(binance_symbol: str) -> str:
    """Map a Binance exchange symbol to the canonical Vexora symbol."""
    if binance_symbol not in _BINANCE_TO_VEXORA:
        raise FundingClientError(
            f"Unsupported Binance symbol: {binance_symbol!r}. "
            f"Supported: {sorted(_BINANCE_TO_VEXORA)}"
        )
    return _BINANCE_TO_VEXORA[binance_symbol]


def _vexora_to_binance_symbol(vexora_symbol: str) -> str:
    """Map a canonical Vexora symbol to the Binance exchange symbol."""
    if vexora_symbol not in _VEXORA_TO_BINANCE:
        raise FundingClientError(
            f"Unsupported Vexora symbol for funding ingestion: "
            f"{vexora_symbol!r}. Supported: {sorted(_VEXORA_TO_BINANCE)}"
        )
    return _VEXORA_TO_BINANCE[vexora_symbol]


@dataclass(frozen=True)
class FundingIngestionResult:
    """Result of a funding rate ingestion run."""

    dataset_id: str
    symbol: str
    exchange_symbol: str
    row_count: int
    first_funding_time_utc: datetime.datetime
    last_funding_time_utc: datetime.datetime
    partition_path: str
    manifest_path: str
    file_sha256: str
    content_sha256: str


class FundingIngestionPipeline:
    """Ingests Binance USD-M Futures funding rate history into the Data Layer.

    Parameters
    ----------
    client : FundingRateClient
        Configured Binance funding rate client.
    catalog : DatasetCatalog | None
        Catalog for registration. Defaults to a new catalog at the standard
        path.
    server_time : datetime.datetime | None
        Override for Binance server time. Defaults to live server time.
    """

    def __init__(
        self,
        *,
        client: FundingRateClient,
        catalog: DatasetCatalog | None = None,
        server_time: datetime.datetime | None = None,
    ) -> None:
        self._client = client
        self._catalog = catalog or DatasetCatalog()
        self._server_time = server_time

    def _resolve_server_time(self) -> datetime.datetime:
        if self._server_time is not None:
            return ensure_utc(self._server_time)
        return self._client.server_time()

    def ingest(
        self,
        *,
        symbol: str,
        start_utc: datetime.datetime,
        end_utc: datetime.datetime,
        page_size: int = 1000,
        provenance: dict | None = None,
    ) -> FundingIngestionResult:
        """Ingest historical funding rate events for a symbol/time range.

        Parameters
        ----------
        symbol : str
            Canonical Vexora symbol (e.g. "BTC/USDT:USDT").
        start_utc : datetime.datetime
            Inclusive lower bound on funding_time_utc (UTC-aware).
        end_utc : datetime.datetime
            Exclusive upper bound on funding_time_utc (UTC-aware).
        page_size : int
            Max events per Binance request (max 1000).
        provenance : dict | None
            Extra provenance metadata to record in the manifest.

        Returns
        -------
        FundingIngestionResult
            Dataset identity, storage location, and summary statistics.

        Raises
        ------
        FundingClientError
            If the symbol/timeframe is unsupported or ingestion fails.
        FundingValidationError
            If fetched events fail integrity validation.
        """
        try:
            get_instrument(symbol)
        except Exception as exc:
            raise FundingClientError(
                f"Unknown or unsupported symbol: {symbol!r}: {exc}"
            ) from exc

        start_utc = ensure_utc(start_utc)
        end_utc = ensure_utc(end_utc)
        if start_utc >= end_utc:
            raise FundingClientError(
                f"start_utc {start_utc.isoformat()} must be before "
                f"end_utc {end_utc.isoformat()}"
            )

        binance_symbol = _vexora_to_binance_symbol(symbol)

        # Determine server time (used for completeness validation).
        server_time = self._resolve_server_time()

        # --- Pagination: fetch funding events page by page ---
        # Binance startTime/endTime are INCLUSIVE. We paginate by advancing
        # the cursor to the last returned fundingTime + 1 ms, never assuming
        # a fixed 8-hour interval.
        all_events: list[dict] = []
        cursor_ms = utc_to_ms(start_utc)
        end_ms = utc_to_ms(end_utc)

        while cursor_ms <= end_ms:
            page = self._client.funding_rates(
                symbol=binance_symbol,
                start_time_ms=cursor_ms,
                end_time_ms=end_ms,
                limit=page_size,
            )
            if not page:
                break

            all_events.extend(page)

            # Advance cursor to last fundingTime + 1 ms (avoids duplicates,
            # no skipped boundaries, does not assume fixed interval).
            last_funding_time_ms = page[-1]["funding_time_ms"]
            cursor_ms = last_funding_time_ms + 1

            # Safety: stop if cursor has passed end_ms.
            if cursor_ms > end_ms:
                break

            # Safety: if we got fewer than page_size results, no more data.
            if len(page) < page_size:
                break

        if not all_events:
            raise FundingClientError(
                f"No funding rate events found for {symbol} "
                f"in range [{start_utc.isoformat()}, {end_utc.isoformat()})."
            )

        # --- Validate: no duplicate timestamps, chronology ---
        seen_times: set[int] = set()
        previous_time_ms: int | None = None
        for idx, ev in enumerate(all_events):
            ft_ms = ev["funding_time_ms"]
            if ft_ms in seen_times:
                raise FundingValidationError(
                    f"Duplicate funding_time at index {idx}: {ft_ms}"
                )
            seen_times.add(ft_ms)
            if previous_time_ms is not None and ft_ms <= previous_time_ms:
                raise FundingValidationError(
                    f"Funding events not strictly chronological at index {idx}: "
                    f"{ft_ms} <= {previous_time_ms}"
                )
            previous_time_ms = ft_ms

        # --- Validate: events within requested range ---
        # Binance startTime/endTime are inclusive, so we filter out events
        # at or after end_utc (exclusive upper bound).
        filtered_events: list[dict] = []
        for ev in all_events:
            ft_utc = ms_to_utc(ev["funding_time_ms"])
            if ft_utc >= end_utc:
                continue
            filtered_events.append(ev)

        if not filtered_events:
            raise FundingClientError(
                f"No funding rate events within range "
                f"[{start_utc.isoformat()}, {end_utc.isoformat()})."
            )

        # --- Convert to FundingRateEvent objects ---
        funding_events: list[FundingRateEvent] = []
        for ev in filtered_events:
            funding_events.append(
                FundingRateEvent(
                    canonical_symbol=symbol,
                    exchange_symbol=ev["exchange_symbol"],
                    funding_time_utc=ms_to_utc(ev["funding_time_ms"]),
                    funding_rate=ev["funding_rate"],
                    mark_price=ev["mark_price"],
                    rate_type=ev.get("rate_type"),
                )
            )

        # --- Validate mark prices and funding rates ---
        for idx, ev in enumerate(funding_events):
            if ev.mark_price <= 0:
                raise FundingValidationError(
                    f"Invalid mark_price at index {idx}: {ev.mark_price}"
                )
            if not isinstance(ev.funding_rate, (int, float)) or isinstance(
                ev.funding_rate, bool
            ):
                raise FundingValidationError(
                    f"Invalid funding_rate at index {idx}: {ev.funding_rate}"
                )

        # --- Store to immutable Parquet ---
        store_result = store_funding(funding_events, symbol)
        version = store_result["version"]
        content_sha256 = compute_funding_content_sha256(funding_events)

        # --- Write manifest with provenance ---
        if provenance is None:
            provenance = {}

        provenance = dict(provenance)
        provenance.update(
            {
                "exchange": "Binance",
                "market_type": "USD-M Futures",
                "exchange_symbol": binance_symbol,
                "canonical_symbol": symbol,
                "data_type": "funding_rate",
                "requested_start_utc": start_utc.isoformat(),
                "requested_end_utc": end_utc.isoformat(),
                "source_endpoint": "https://fapi.binance.com/fapi/v1/fundingRate",
                "server_time_utc": server_time.isoformat(),
                "retrieved_utc": utc_now().isoformat(),
            }
        )

        from vexora.data.funding.manifest import _manifest_path

        manifest_path = _manifest_path(symbol, version)
        manifest = write_funding_manifest(
            symbol=symbol,
            rows=funding_events,
            file_sha256=store_result["file_sha256"],
            content_sha256=content_sha256,
            version=version,
            provenance=provenance,
            created_utc=utc_now(),
        )

        # --- Register in DuckDB catalog ---
        catalog = self._catalog
        dataset_id = catalog.register_funding_dataset(manifest_path=manifest_path)

        return FundingIngestionResult(
            dataset_id=dataset_id,
            symbol=symbol,
            exchange_symbol=binance_symbol,
            row_count=len(funding_events),
            first_funding_time_utc=funding_events[0].funding_time_utc,
            last_funding_time_utc=funding_events[-1].funding_time_utc,
            partition_path=str(store_result["partition_path"]),
            manifest_path=str(manifest_path),
            file_sha256=store_result["file_sha256"],
            content_sha256=content_sha256,
        )


__all__: list[str] = [
    "FundingIngestionPipeline",
    "FundingIngestionResult",
    "_vexora_to_binance_symbol",
    "_binance_to_vexora_symbol",
]
