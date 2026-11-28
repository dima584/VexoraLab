"""Unit tests for vexora.data.validation — OHLCV validation."""

from __future__ import annotations

import datetime
from decimal import Decimal

import unittest

from vexora.data.contracts import ohlcv_row_from_dict
from vexora.data.errors import ValidationError
from vexora.data.timestamps import ensure_utc
from vexora.data.validation import validate_no_future_data, validate_ohlcv_rows

_UTC = datetime.timezone.utc


def _make_raw_row(
    *,
    symbol: str = "BTC/USDT:USDT",
    open_utc: datetime.datetime | None = None,
    tf_minutes: int = 60,
    open_: float = 45000.0,
    high: float = 45100.0,
    low: float = 44900.0,
    close: float = 45050.0,
    volume: float = 10.5,
    quote_volume: float = 472500.0,
    trade_count: int = 100,
) -> dict:
    if open_utc is None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)
    close_utc = open_utc + datetime.timedelta(minutes=tf_minutes)
    return {
        "symbol": symbol,
        "open_utc": open_utc,
        "close_utc": close_utc,
        "tf_minutes": tf_minutes,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
        "quote_volume": quote_volume,
        "trade_count": trade_count,
    }


class TestValidateOhlcvRows(unittest.TestCase):
    """Test OHLCV row validation."""

    def test_valid_rows(self) -> None:
        rows = [
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)),
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=_UTC)),
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 12, 0, 0, tzinfo=_UTC)),
        ]
        result = validate_ohlcv_rows(rows)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0].symbol, "BTC/USDT:USDT")
        self.assertEqual(result[0].tf_minutes, 60)

    def test_empty_list_raises(self) -> None:
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows([])

    def test_mixed_symbols_raises(self) -> None:
        rows = [
            _make_raw_row(symbol="BTC/USDT:USDT", open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)),
            _make_raw_row(symbol="1000PEPE/USDT:USDT", open_utc=datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=_UTC)),
        ]
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows(rows)

    def test_mixed_timeframes_raises(self) -> None:
        rows = [
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC), tf_minutes=60),
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=_UTC), tf_minutes=30),
        ]
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows(rows)

    def test_duplicate_open_utc_raises(self) -> None:
        rows = [
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)),
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)),
        ]
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows(rows)

    def test_out_of_order_raises(self) -> None:
        rows = [
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=_UTC)),
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)),
        ]
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows(rows)

    def test_gap_raises(self) -> None:
        rows = [
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC), tf_minutes=60),
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 12, 0, 0, tzinfo=_UTC), tf_minutes=60),
        ]
        with self.assertRaises(ValidationError) as ctx:
            validate_ohlcv_rows(rows)
        self.assertIn("gap", str(ctx.exception).lower())

    def test_wrong_close_utc_raises(self) -> None:
        open_utc = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)
        wrong_close = open_utc + datetime.timedelta(hours=2)  # should be +1h
        rows = [
            {
                "symbol": "BTC/USDT:USDT",
                "open_utc": open_utc,
                "close_utc": wrong_close,
                "tf_minutes": 60,
                "open": 45000.0,
                "high": 45100.0,
                "low": 44900.0,
                "close": 45050.0,
                "volume": 10.5,
                "quote_volume": 472500.0,
                "trade_count": 100,
            }
        ]
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows(rows)

    def test_naive_timestamp_converted_to_utc(self) -> None:
        """Naive timestamps are normalized to UTC by ohlcv_row_from_dict."""
        rows = [
            _make_raw_row(
                open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0),  # naive
            )
        ]
        result = validate_ohlcv_rows(rows)
        self.assertIsNotNone(result[0].open_utc.tzinfo)

    def test_ohlc_invalid_high_low(self) -> None:
        rows = [
            _make_raw_row(
                open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC),
                high=44800.0,  # below open and close
                low=44900.0,
            )
        ]
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows(rows)

    def test_negative_volume_raises(self) -> None:
        rows = [
            _make_raw_row(
                open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC),
                volume=-1.0,
            )
        ]
        with self.assertRaises(ValidationError):
            validate_ohlcv_rows(rows)


class TestValidateNoFutureData(unittest.TestCase):
    """Test no-look-ahead validation."""

    def test_all_closed_passes(self) -> None:
        rows = validate_ohlcv_rows([
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)),
        ])
        validate_no_future_data(
            rows,
            as_of=datetime.datetime(2024, 1, 15, 11, 0, 0, tzinfo=_UTC),
        )

    def test_future_candle_raises(self) -> None:
        rows = validate_ohlcv_rows([
            _make_raw_row(open_utc=datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)),
        ])
        with self.assertRaises(ValidationError):
            validate_no_future_data(
                rows,
                as_of=datetime.datetime(2024, 1, 15, 10, 30, 0, tzinfo=_UTC),
            )


if __name__ == "__main__":
    unittest.main()
