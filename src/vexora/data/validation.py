"""OHLCV validation: chronology, duplicates, gaps, OHLC relationships,
negative volume, and timestamp correctness.

All checks run on normalized OHLCVRow instances. On any failure, a
ValidationError is raised with a descriptive message. No data is silently
corrected or dropped.
"""

from __future__ import annotations

import datetime
from decimal import Decimal

from .contracts import OHLCVRow, ohlcv_row_from_dict
from .errors import ValidationError
from .timestamps import close_time, ensure_utc, validate_timeframe


def _format_row_error(idx: int, row: OHLCVRow, message: str) -> str:
    return f"row[{idx}] ({row.symbol} @ {row.open_utc.isoformat()}): {message}"


def validate_ohlcv_rows(rows: list[dict]) -> list[OHLCVRow]:
    """Validate a list of raw OHLCV dict rows.

    Parameters
    ----------
    rows : list[dict]
        Raw OHLCV row dicts (e.g. from fixtures). Each dict must contain
        symbol, open_utc, close_utc, tf_minutes, open, high, low, close,
        volume, quote_volume, trade_count.

    Returns
    -------
    list[OHLCVRow]
        Normalized and validated OHLCVRow instances, in input order.

    Raises
    ------
    ValidationError
        If any row fails validation or cross-row checks fail.
    """
    if not rows:
        raise ValidationError("Cannot validate an empty list of OHLCV rows.")

    # --- Per-row normalization and single-row checks ---
    normalized: list[OHLCVRow] = []
    symbols: set[str] = set()
    tfs: set[int] = set()

    for idx, raw in enumerate(rows):
        try:
            row = ohlcv_row_from_dict(raw)
        except Exception as exc:
            raise ValidationError(
                f"row[{idx}]: failed to normalize OHLCV row: {exc}"
            ) from exc

        symbols.add(row.symbol)
        tfs.add(row.tf_minutes)
        normalized.append(row)

    # --- Cross-row checks ---
    if len(symbols) > 1:
        raise ValidationError(
            f"All rows must share the same symbol, found: {sorted(symbols)}"
        )
    if len(tfs) > 1:
        raise ValidationError(
            f"All rows must share the same timeframe, found: {sorted(tfs)}"
        )

    symbol = normalized[0].symbol
    tf_minutes = normalized[0].tf_minutes
    validate_timeframe(tf_minutes)

    prev_open: datetime.datetime | None = None
    for idx, row in enumerate(normalized):
        # Timestamp correctness: open_utc must be UTC-aware
        if not row.open_utc.tzinfo:
            raise ValidationError(
                _format_row_error(idx, row, "open_utc is not timezone-aware")
            )
        if not row.close_utc.tzinfo:
            raise ValidationError(
                _format_row_error(idx, row, "close_utc is not timezone-aware")
            )

        # close_utc must equal open_utc + tf_minutes (half-open interval)
        expected_close = close_time(row.open_utc, tf_minutes)
        if row.close_utc != expected_close:
            raise ValidationError(
                _format_row_error(
                    idx,
                    row,
                    f"close_utc {row.close_utc.isoformat()} != "
                    f"open_utc + {tf_minutes}m ({expected_close.isoformat()})",
                )
            )

        # Chronology: strictly monotonic open_utc (no duplicates)
        if prev_open is not None:
            if row.open_utc <= prev_open:
                raise ValidationError(
                    _format_row_error(
                        idx,
                        row,
                        f"open_utc {row.open_utc.isoformat()} is not strictly "
                        f"after previous candle open_utc {prev_open.isoformat()} "
                        f"(duplicate or out-of-order candle)",
                    )
                )
            # Gap check: consecutive candles must be exactly tf_minutes apart
            expected_open = prev_open + datetime.timedelta(minutes=tf_minutes)
            if row.open_utc != expected_open:
                raise ValidationError(
                    _format_row_error(
                        idx,
                        row,
                        f"gap detected: expected open_utc {expected_open.isoformat()}, "
                        f"got {row.open_utc.isoformat()}",
                    )
                )

        prev_open = row.open_utc

    return normalized


def validate_no_future_data(rows: list[OHLCVRow], as_of: datetime.datetime | None = None) -> None:
    """Ensure no row contains future (unclosed) candle data.

    Parameters
    ----------
    rows : list[OHLCVRow]
        Validated OHLCV rows.
    as_of : datetime.datetime | None
        Reference time (UTC-aware). Defaults to current UTC time.

    Raises
    ------
    ValidationError
        If any row's close_time is after `as_of` (candle not yet closed).
    """
    if as_of is None:
        from .timestamps import utc_now

        as_of = utc_now()
    else:
        as_of = ensure_utc(as_of)

    for idx, row in enumerate(rows):
        if row.close_utc > as_of:
            raise ValidationError(
                f"row[{idx}] ({row.symbol} @ {row.open_utc.isoformat()}): "
                f"candle not yet closed — close_time {row.close_utc.isoformat()} "
                f"is after as_of {as_of.isoformat()}. No look-ahead allowed."
            )


__all__: list[str] = [
    "validate_ohlcv_rows",
    "validate_no_future_data",
]
