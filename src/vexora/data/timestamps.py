"""UTC-aware timestamps, half-open candle intervals, and timeframe validation.

Conventions
-----------
- All timestamps are UTC-aware `datetime` objects.
- Candle interval is half-open: [open_time, close_time).
- close_time = open_time + timeframe.
- A candle is "closed" (available for signals) only after close_time has passed.
"""

from __future__ import annotations

import datetime

from .errors import TimestampError

_UTC = datetime.timezone.utc


def ensure_utc(dt: datetime.datetime) -> datetime.datetime:
    """Return a UTC-aware datetime.

    If the input is naive, it is assumed to be UTC and tzinfo is attached.
    If the input is in another timezone, it is converted to UTC.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=_UTC)
    return dt.astimezone(_UTC)


def utc_now() -> datetime.datetime:
    """Return the current time as a UTC-aware datetime."""
    return datetime.datetime.now(_UTC)


def is_utc_aware(dt: datetime.datetime) -> bool:
    """Return True if the datetime has UTC timezone info."""
    return dt.tzinfo is not None and dt.utcoffset() == datetime.timedelta(0)


def close_time(open_utc: datetime.datetime, tf_minutes: int) -> datetime.datetime:
    """Compute the exclusive close timestamp of a candle.

    Parameters
    ----------
    open_utc : datetime.datetime
        Candle open timestamp (UTC-aware).
    tf_minutes : int
        Timeframe in minutes (positive).

    Returns
    -------
    datetime.datetime
        close_time = open_time + tf_minutes (exclusive upper bound).
    """
    _validate_timeframe(tf_minutes)
    open_utc = ensure_utc(open_utc)
    return open_utc + datetime.timedelta(minutes=tf_minutes)


def is_candle_closed(
    open_utc: datetime.datetime,
    tf_minutes: int,
    now: datetime.datetime | None = None,
) -> bool:
    """Return True if the candle is closed (close_time <= now).

    Parameters
    ----------
    open_utc : datetime.datetime
        Candle open timestamp (UTC-aware).
    tf_minutes : int
        Timeframe in minutes.
    now : datetime.datetime | None
        Reference time. Defaults to current UTC time.

    Returns
    -------
    bool
        True if close_time <= now; False if the candle is still open.
    """
    if now is None:
        now = utc_now()
    else:
        now = ensure_utc(now)
    return close_time(open_utc, tf_minutes) <= now


def _validate_timeframe(tf_minutes: int) -> None:
    """Validate that a timeframe is a positive integer number of minutes.

    Raises
    ------
    TimestampError
        If tf_minutes is not a positive integer.
    """
    if not isinstance(tf_minutes, int) or isinstance(tf_minutes, bool):
        raise TimestampError(
            f"tf_minutes must be an integer, got {type(tf_minutes).__name__}: {tf_minutes!r}"
        )
    if tf_minutes <= 0:
        raise TimestampError(
            f"tf_minutes must be positive, got {tf_minutes}"
        )


def validate_timeframe(tf_minutes: int) -> None:
    """Public validation of a timeframe value.

    Parameters
    ----------
    tf_minutes : int
        Timeframe in minutes.

    Raises
    ------
    TimestampError
        If tf_minutes is not a positive integer.
    """
    _validate_timeframe(tf_minutes)


def interval_minutes(tf_minutes: int) -> int:
    """Return the timeframe in minutes (identity, after validation)."""
    _validate_timeframe(tf_minutes)
    return tf_minutes


__all__: list[str] = [
    "ensure_utc",
    "utc_now",
    "is_utc_aware",
    "close_time",
    "is_candle_closed",
    "validate_timeframe",
    "interval_minutes",
]
