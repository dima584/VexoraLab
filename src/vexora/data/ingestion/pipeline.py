"""Binance USD-M historical data ingestion pipeline.

Phase 1.0 — Task 1.5: Binance USD-M Historical Data Ingestion.

Orchestrates:

    Binance REST client → pagination → validation → Parquet storage →
    manifest → DuckDB catalog registration.

Reuses the existing Data Layer (OHLCVRow, validate_ohlcv_rows,
store_ohlcv, write_manifest, DatasetCatalog). No second storage system.

Public market data only — no API keys, no private endpoints, no trading.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Sequence

from vexora.data.catalog import DatasetCatalog
from vexora.data.contracts import OHLCVRow
from vexora.data.manifest import (
    _manifest_path,
    compute_content_sha256,
    compute_dataset_id,
    write_manifest,
)
from vexora.data.storage import store_ohlcv
from vexora.data.symbols import get_instrument
from vexora.data.timestamps import (
    close_time,
    ensure_utc,
    interval_minutes,
    utc_now,
)
from vexora.data.validation import validate_ohlcv_rows, validate_no_future_data

from .client import BinanceRestClient, interval_to_minutes, minutes_to_interval
from .errors import (
    IngestionError,
    IngestionGapError,
    IngestionValidationError,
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
        raise IngestionError(
            f"Unsupported Binance symbol: {binance_symbol!r}. "
            f"Supported: {sorted(_BINANCE_TO_VEXORA)}"
        )
    return _BINANCE_TO_VEXORA[binance_symbol]


def _vexora_to_binance_symbol(vexora_symbol: str) -> str:
    """Map a canonical Vexora symbol to the Binance exchange symbol."""
    if vexora_symbol not in _VEXORA_TO_BINANCE:
        raise IngestionError(
            f"Unsupported Vexora symbol for ingestion: {vexora_symbol!r}. "
            f"Supported: {sorted(_VEXORA_TO_BINANCE)}"
        )
    return _VEXORA_TO_BINANCE[vexora_symbol]


def _ms_to_utc(ms: int) -> datetime.datetime:
    """Convert epoch milliseconds to a UTC-aware datetime.

    Uses integer arithmetic to avoid floating-point precision loss on
    large millisecond values.
    """
    seconds, millis = divmod(ms, 1000)
    return datetime.datetime.fromtimestamp(seconds, tz=_UTC) + datetime.timedelta(
        milliseconds=millis
    )


def _utc_to_ms(dt: datetime.datetime) -> int:
    """Convert a UTC-aware datetime to epoch milliseconds."""
    epoch = datetime.datetime(1970, 1, 1, tzinfo=_UTC)
    delta = dt - epoch
    return delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000


@dataclass(frozen=True)
class IngestionResult:
    """Result of a dataset ingestion run."""

    dataset_id: str
    symbol: str
    tf_minutes: int
    exchange_symbol: str
    interval: str
    row_count: int
    first_open_utc: datetime.datetime
    last_open_utc: datetime.datetime
    partition_path: str
    manifest_path: str
    file_sha256: str
    content_sha256: str


class IngestionPipeline:
    """Ingests Binance USD-M Futures OHLCV data into the Data Layer.

    Parameters
    ----------
    client : BinanceRestClient
        Configured Binance REST client.
    catalog : DatasetCatalog | None
        Catalog for registration. Defaults to a new catalog at the standard
        path.
    server_time : datetime.datetime | None
        Override for Binance server time (used to determine candle closure).
        Defaults to live server time fetched from Binance.
    """

    def __init__(
        self,
        *,
        client: BinanceRestClient,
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
        tf_minutes: int,
        start_utc: datetime.datetime,
        end_utc: datetime.datetime,
        page_size: int = 1000,
        provenance: dict | None = None,
    ) -> IngestionResult:
        """Ingest historical OHLCV candles for a symbol/timeframe range.

        Parameters
        ----------
        symbol : str
            Canonical Vexora symbol (e.g. "BTC/USDT:USDT").
        tf_minutes : int
            Timeframe in minutes.
        start_utc : datetime.datetime
            Inclusive lower bound on candle open time (UTC-aware).
        end_utc : datetime.datetime
            Exclusive upper bound on candle open time (UTC-aware).
        page_size : int
            Max candles per Binance request (max 1000).
        provenance : dict | None
            Extra provenance metadata to record in the manifest.

        Returns
        -------
        IngestionResult
            Dataset identity, storage location, and summary statistics.

        Raises
        ------
        IngestionError
            If the symbol/timeframe is unsupported, the range is invalid,
            or ingestion fails.
        IngestionValidationError
            If fetched candles fail integrity validation.
        IngestionGapError
            If gaps are detected in the candle series.
        """
        try:
            get_instrument(symbol)  # raises SymbolError if unknown
        except Exception as exc:
            raise IngestionError(
                f"Unknown or unsupported symbol: {symbol!r}: {exc}"
            ) from exc
        try:
            interval_minutes(tf_minutes)  # validates positive int
        except Exception as exc:
            raise IngestionError(
                f"Invalid timeframe {tf_minutes}: {exc}"
            ) from exc
        interval = minutes_to_interval(tf_minutes)  # maps to Binance interval

        start_utc = ensure_utc(start_utc)
        end_utc = ensure_utc(end_utc)
        if start_utc >= end_utc:
            raise IngestionError(
                f"start_utc {start_utc.isoformat()} must be before "
                f"end_utc {end_utc.isoformat()}"
            )

        # Map to Binance symbol.
        binance_symbol = _vexora_to_binance_symbol(symbol)

        # Validate symbol/interval against Binance exchangeInfo.
        self._client.validate_symbol_interval(binance_symbol, interval)

        # Determine server time for candle-completion checks.
        server_time = self._resolve_server_time()

        # --- Pagination: fetch candles page by page ---
        interval_ms = tf_minutes * 60 * 1000
        all_klines: list[dict] = []
        cursor_ms = _utc_to_ms(start_utc)
        end_ms = _utc_to_ms(end_utc)

        while cursor_ms < end_ms:
            page = self._client.klines(
                symbol=binance_symbol,
                interval=interval,
                start_time_ms=cursor_ms,
                end_time_ms=end_ms,
                limit=page_size,
            )
            if not page:
                break  # No more data available from Binance.

            all_klines.extend(page)

            # Advance cursor to the open time of the next candle after the
            # last returned one (avoids duplicates, no skipped boundaries).
            last_open_ms = page[-1]["open_time"]
            cursor_ms = last_open_ms + interval_ms

            # Safety: stop if cursor has passed end_ms.
            if cursor_ms >= end_ms:
                break

        # --- Candle completion: exclude incomplete current candle ---
        # Binance closeTime is inclusive (openTime + interval_ms - 1).
        # Internal close_utc is exclusive (openTime + interval_ms).
        # A candle is complete only when openTime + interval_ms <= server_time_ms.
        server_time_ms = _utc_to_ms(server_time)
        closed_klines: list[dict] = []
        for k in all_klines:
            open_dt = _ms_to_utc(k["open_time"])
            # Validate Binance closeTime consistency with the interval.
            expected_binance_close_ms = k["open_time"] + interval_ms - 1
            if k["close_time"] != expected_binance_close_ms:
                raise IngestionValidationError(
                    f"Binance closeTime {k['close_time']} does not match "
                    f"expected openTime + interval_ms - 1 = {expected_binance_close_ms} "
                    f"for candle opening at {open_dt.isoformat()}"
                )
            # Candle is complete only when exclusive close <= server_time.
            exclusive_close_ms = k["open_time"] + interval_ms
            if exclusive_close_ms > server_time_ms:
                continue  # Not yet closed — exclude (look-ahead protection).
            # Respect user end boundary (exclusive on open_time).
            if open_dt >= end_utc:
                continue
            closed_klines.append(k)

        if not closed_klines:
            raise IngestionError(
                f"No closed candles found for {symbol} {tf_minutes}m "
                f"in range [{start_utc.isoformat()}, {end_utc.isoformat()})."
            )

        # --- Convert to OHLCVRow dicts ---
        rows_dict: list[dict] = []
        for k in closed_klines:
            open_dt = _ms_to_utc(k["open_time"])
            # Internal close_utc is exclusive: openTime + interval_ms.
            close_dt = open_dt + datetime.timedelta(minutes=tf_minutes)
            rows_dict.append(
                {
                    "symbol": symbol,
                    "open_utc": open_dt,
                    "close_utc": close_dt,
                    "tf_minutes": tf_minutes,
                    "open": k["open"],
                    "high": k["high"],
                    "low": k["low"],
                    "close": k["close"],
                    "volume": k["volume"],
                    "quote_volume": k["quote_volume"],
                    "trade_count": k["trade_count"],
                }
            )

        # --- Validate chronology, duplicates, gaps, OHLC relationships ---
        try:
            rows = validate_ohlcv_rows(rows_dict)
        except Exception as exc:
            raise IngestionValidationError(
                f"Fetched candles failed validation for {symbol} {tf_minutes}m: {exc}"
            ) from exc

        # --- Reject future (unclosed) data as an extra safety net ---
        try:
            validate_no_future_data(rows, as_of=server_time)
        except Exception as exc:
            raise IngestionValidationError(
                f"Fetched candles contain unclosed data: {exc}"
            ) from exc

        # --- Store to immutable Parquet ---
        store_result = store_ohlcv(rows, symbol, tf_minutes)
        version = store_result["version"]
        content_sha256 = compute_content_sha256(rows)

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
                "interval": interval,
                "requested_start_utc": start_utc.isoformat(),
                "requested_end_utc": end_utc.isoformat(),
                "source_endpoint": "https://fapi.binance.com/fapi/v1/klines",
                "server_time_utc": server_time.isoformat(),
                "retrieved_utc": utc_now().isoformat(),
            }
        )

        manifest_path = _manifest_path(symbol, tf_minutes, version)
        manifest = write_manifest(
            symbol=symbol,
            tf_minutes=tf_minutes,
            rows=rows,
            file_sha256=store_result["file_sha256"],
            content_sha256=content_sha256,
            version=version,
            provenance=provenance,
            created_utc=utc_now(),
        )

        # --- Register in DuckDB catalog ---
        catalog = self._catalog
        dataset_id = catalog.register_dataset(manifest_path=manifest_path)

        return IngestionResult(
            dataset_id=dataset_id,
            symbol=symbol,
            tf_minutes=tf_minutes,
            exchange_symbol=binance_symbol,
            interval=interval,
            row_count=len(rows),
            first_open_utc=rows[0].open_utc,
            last_open_utc=rows[-1].close_utc,
            partition_path=str(store_result["partition_path"]),
            manifest_path=str(manifest_path),
            file_sha256=store_result["file_sha256"],
            content_sha256=content_sha256,
        )


__all__: list[str] = [
    "IngestionPipeline",
    "IngestionResult",
    "_vexora_to_binance_symbol",
    "_binance_to_vexora_symbol",
]
