"""Historical data loader for the research pipeline.

Phase 1.0 — Task 1.4: Historical Research Pipeline.

Loads a registered dataset through the existing DatasetCatalog and converts
query results into validated OHLCVRow objects ready for simulation.

No external API calls; no fabricated candles.
"""

from __future__ import annotations

import datetime
from typing import Sequence

from vexora.data.catalog import DatasetCatalog
from vexora.data.contracts import OHLCVRow, ohlcv_row_from_dict
from vexora.data.symbols import get_instrument
from vexora.data.timestamps import validate_timeframe

from .errors import DatasetNotFoundError, InvalidRangeError, ResearchError

_UTC = datetime.timezone.utc


class DatasetLoader:
    """Loads historical OHLCV data from a registered dataset."""

    def __init__(self, catalog: DatasetCatalog | None = None) -> None:
        self._catalog = catalog or DatasetCatalog()

    def load(
        self,
        *,
        symbol: str,
        tf_minutes: int,
        start_utc: datetime.datetime | None = None,
        end_utc: datetime.datetime | None = None,
    ) -> list[OHLCVRow]:
        """Load chronological OHLCV candles for a registered dataset.

        Parameters
        ----------
        symbol : str
            Canonical Vexora symbol (e.g. "BTC/USDT:USDT").
        tf_minutes : int
            Timeframe in minutes.
        start_utc : datetime.datetime | None
            Inclusive lower bound on open_utc (UTC-aware).
        end_utc : datetime.datetime | None
            Exclusive upper bound on open_utc (UTC-aware).

        Returns
        -------
        list[OHLCVRow]
            Validated, chronological candles.

        Raises
        ------
        DatasetNotFoundError
            If no dataset is registered for the symbol/timeframe.
        InvalidRangeError
            If start_utc >= end_utc, or bounds are naive.
        """
        # Validate symbol is a known instrument.
        get_instrument(symbol)  # raises SymbolError if unknown
        validate_timeframe(tf_minutes)

        # Normalize bounds to UTC.
        if start_utc is not None:
            if start_utc.tzinfo is None:
                raise InvalidRangeError("start_utc must be UTC-aware")
            start_utc = start_utc.astimezone(_UTC)
        if end_utc is not None:
            if end_utc.tzinfo is None:
                raise InvalidRangeError("end_utc must be UTC-aware")
            end_utc = end_utc.astimezone(_UTC)
        if start_utc is not None and end_utc is not None and start_utc >= end_utc:
            raise InvalidRangeError(
                f"start_utc {start_utc!r} must be before end_utc {end_utc!r}"
            )

        # Reject missing datasets before querying.
        registered = self._catalog.list_datasets()
        has_dataset = any(
            d["symbol"] == symbol and d["tf_minutes"] == tf_minutes
            for d in registered
        )
        if not has_dataset:
            raise DatasetNotFoundError(
                f"No registered dataset for symbol={symbol!r} tf_minutes={tf_minutes}. "
                "Register a dataset via DatasetCatalog before loading."
            )

        rows_dict = self._catalog.query_ohlcv(
            symbol=symbol,
            tf_minutes=tf_minutes,
            start_utc=start_utc,
            end_utc=end_utc,
        )

        if not rows_dict:
            return []

        # Convert to validated OHLCVRow objects (constructor enforces OHLC,
        # timestamp half-open interval, non-negative volume, UTC-awareness).
        candles: list[OHLCVRow] = [ohlcv_row_from_dict(d) for d in rows_dict]

        # Validate strict chronology and no duplicates (query_ohlcv orders by
        # open_utc, but we re-verify defensively).
        previous_open: datetime.datetime | None = None
        for row in candles:
            if previous_open is not None and row.open_utc <= previous_open:
                raise ResearchError(
                    "dataset candles are not strictly chronological "
                    "(duplicate or out-of-order candle)"
                )
            previous_open = row.open_utc

        return candles

    def find_dataset_id(self, symbol: str, tf_minutes: int) -> str | None:
        """Return the first registered dataset_id for the symbol/timeframe.

        Returns None if no dataset is registered.
        """
        registered = self._catalog.list_datasets()
        for d in registered:
            if d["symbol"] == symbol and d["tf_minutes"] == tf_minutes:
                return d["dataset_id"]
        return None

    def __enter__(self) -> "DatasetLoader":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self._catalog.close()


def load_dataset(
    *,
    symbol: str,
    tf_minutes: int,
    start_utc: datetime.datetime | None = None,
    end_utc: datetime.datetime | None = None,
    catalog: DatasetCatalog | None = None,
) -> list[OHLCVRow]:
    """Convenience function: load a registered dataset as OHLCVRow objects.

    See DatasetLoader.load for parameter and exception semantics.
    """
    loader = DatasetLoader(catalog=catalog)
    try:
        return loader.load(
            symbol=symbol,
            tf_minutes=tf_minutes,
            start_utc=start_utc,
            end_utc=end_utc,
        )
    finally:
        loader.close()


__all__: list[str] = [
    "DatasetLoader",
    "load_dataset",
    "DatasetNotFoundError",
    "InvalidRangeError",
    "InsufficientDataError",
]
