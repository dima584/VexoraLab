"""Unit tests for vexora.data.timestamps — UTC timestamps, half-open intervals."""

from __future__ import annotations

import datetime
import unittest

from vexora.data.errors import TimestampError
from vexora.data.timestamps import (
    close_time,
    ensure_utc,
    is_candle_closed,
    is_utc_aware,
    utc_now,
    validate_timeframe,
)


class TestEnsureUtc(unittest.TestCase):
    """Test UTC timezone handling."""

    def test_naive_datetime_becomes_utc(self) -> None:
        naive = datetime.datetime(2024, 1, 15, 10, 30, 0)
        result = ensure_utc(naive)
        self.assertEqual(result.tzinfo, datetime.timezone.utc)
        self.assertEqual(result.hour, 10)

    def test_utc_datetime_passthrough(self) -> None:
        aware = datetime.datetime(2024, 1, 15, 10, 30, 0, tzinfo=datetime.timezone.utc)
        self.assertIs(ensure_utc(aware), aware)

    def test_non_utc_converted(self) -> None:
        est = datetime.timezone(datetime.timedelta(hours=-5))
        dt_est = datetime.datetime(2024, 1, 15, 5, 30, 0, tzinfo=est)
        result = ensure_utc(dt_est)
        self.assertEqual(result.tzinfo, datetime.timezone.utc)
        self.assertEqual(result.hour, 10)  # 5:30 EST = 10:30 UTC


class TestIsUtcAware(unittest.TestCase):
    """Test UTC-aware check."""

    def test_utc_aware(self) -> None:
        dt = datetime.datetime(2024, 1, 15, 10, 30, 0, tzinfo=datetime.timezone.utc)
        self.assertTrue(is_utc_aware(dt))

    def test_naive_not_utc(self) -> None:
        dt = datetime.datetime(2024, 1, 15, 10, 30, 0)
        self.assertFalse(is_utc_aware(dt))

    def test_non_utc_not_utc(self) -> None:
        est = datetime.timezone(datetime.timedelta(hours=-5))
        dt = datetime.datetime(2024, 1, 15, 5, 30, 0, tzinfo=est)
        self.assertFalse(is_utc_aware(dt))


class TestCloseTime(unittest.TestCase):
    """Test half-open candle interval computation."""

    def test_one_hour_candle(self) -> None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
        result = close_time(open_utc, 60)
        expected = datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(result, expected)

    def test_one_minute_candle(self) -> None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
        result = close_time(open_utc, 1)
        expected = datetime.datetime(2024, 1, 15, 10, 1, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(result, expected)

    def test_naive_open_converted(self) -> None:
        open_naive = datetime.datetime(2024, 1, 15, 10, 0, 0)
        result = close_time(open_naive, 60)
        self.assertEqual(result.tzinfo, datetime.timezone.utc)

    def test_invalid_timeframe(self) -> None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
        with self.assertRaises(TimestampError):
            close_time(open_utc, 0)
        with self.assertRaises(TimestampError):
            close_time(open_utc, -60)
        with self.assertRaises(TimestampError):
            close_time(open_utc, 1.5)  # float not int


class TestValidateTimeframe(unittest.TestCase):
    """Test timeframe validation."""

    def test_valid_timeframes(self) -> None:
        for tf in (1, 5, 15, 60, 240, 1440):
            validate_timeframe(tf)  # should not raise

    def test_invalid_timeframes(self) -> None:
        for tf in (0, -1, -60):
            with self.assertRaises(TimestampError):
                validate_timeframe(tf)

    def test_float_rejected(self) -> None:
        with self.assertRaises(TimestampError):
            validate_timeframe(60.0)

    def test_bool_rejected(self) -> None:
        with self.assertRaises(TimestampError):
            validate_timeframe(True)


class TestIsCandleClosed(unittest.TestCase):
    """Test closed-candle boundary."""

    def test_closed_candle(self) -> None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
        now = datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=datetime.timezone.utc)
        self.assertTrue(is_candle_closed(open_utc, 60, now=now))

    def test_open_candle(self) -> None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
        now = datetime.datetime(2024, 1, 15, 10, 30, 0, tzinfo=datetime.timezone.utc)
        self.assertFalse(is_candle_closed(open_utc, 60, now=now))

    def test_exactly_at_close_is_closed(self) -> None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
        now = datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=datetime.timezone.utc)
        self.assertTrue(is_candle_closed(open_utc, 60, now=now))


class TestUtcNow(unittest.TestCase):
    """Test utc_now returns timezone-aware UTC datetime."""

    def test_utc_now_aware(self) -> None:
        result = utc_now()
        self.assertIsNotNone(result.tzinfo)
        self.assertEqual(result.utcoffset(), datetime.timedelta(0))


if __name__ == "__main__":
    unittest.main()
