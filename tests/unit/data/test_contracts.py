"""Unit tests for vexora.data.contracts — OHLCV and instrument Pydantic v2 models."""

from __future__ import annotations

import datetime
from decimal import Decimal

import unittest

from pydantic import ValidationError as PydanticValidationError

from vexora.data.contracts import ExchangeInfo, OHLCVRow, ohlcv_row_from_dict
from vexora.data.errors import SymbolError
from vexora.data.timestamps import ensure_utc

_UTC = datetime.timezone.utc


class TestOHLCVRow(unittest.TestCase):
    """Test OHLCVRow model validation."""

    def _base_row(self) -> dict:
        return {
            "symbol": "BTC/USDT:USDT",
            "open_utc": ensure_utc(datetime.datetime(2024, 1, 15, 10, 0, 0)),
            "close_utc": ensure_utc(datetime.datetime(2024, 1, 15, 11, 0, 0)),
            "tf_minutes": 60,
            "open": 45000.0,
            "high": 45100.0,
            "low": 44900.0,
            "close": 45050.0,
            "volume": 10.5,
            "quote_volume": 472500.0,
            "trade_count": 100,
        }

    def test_valid_row(self) -> None:
        row = OHLCVRow(**self._base_row())
        self.assertEqual(row.symbol, "BTC/USDT:USDT")
        self.assertEqual(row.open, 45000.0)
        self.assertEqual(row.volume, 10.5)

    def test_timestamps_are_utc_aware(self) -> None:
        row = OHLCVRow(**self._base_row())
        self.assertIsNotNone(row.open_utc.tzinfo)
        self.assertIsNotNone(row.close_utc.tzinfo)

    def test_close_utc_must_equal_open_plus_tf(self) -> None:
        data = self._base_row()
        data["close_utc"] = ensure_utc(datetime.datetime(2024, 1, 15, 12, 0, 0))
        with self.assertRaises(PydanticValidationError):
            OHLCVRow(**data)

    def test_high_must_be_ge_open_and_close(self) -> None:
        data = self._base_row()
        data["high"] = 44800.0  # below open and close
        with self.assertRaises(PydanticValidationError):
            OHLCVRow(**data)

    def test_low_must_be_le_open_and_close(self) -> None:
        data = self._base_row()
        data["low"] = 45200.0  # above open and close
        with self.assertRaises(PydanticValidationError):
            OHLCVRow(**data)

    def test_high_must_be_ge_low(self) -> None:
        data = self._base_row()
        data["high"] = 44800.0
        data["low"] = 44900.0  # high < low
        with self.assertRaises(PydanticValidationError):
            OHLCVRow(**data)

    def test_volume_must_be_non_negative(self) -> None:
        data = self._base_row()
        data["volume"] = -1.0
        with self.assertRaises(PydanticValidationError):
            OHLCVRow(**data)

    def test_trade_count_must_be_non_negative(self) -> None:
        data = self._base_row()
        data["trade_count"] = -5
        with self.assertRaises(PydanticValidationError):
            OHLCVRow(**data)

    def test_unknown_symbol_raises(self) -> None:
        data = self._base_row()
        data["symbol"] = "UNKNOWN/USDT:USDT"
        with self.assertRaises(SymbolError):
            OHLCVRow(**data)

    def test_frozen_model(self) -> None:
        row = OHLCVRow(**self._base_row())
        with self.assertRaises(PydanticValidationError):
            row.open = 99999.0


class TestExchangeInfo(unittest.TestCase):
    """Test ExchangeInfo model with Decimal precision."""

    def _base_info(self) -> dict:
        return {
            "symbol": "BTC/USDT:USDT",
            "exchange_base_unit": "BTC",
            "underlying_token": "BTC",
            "underlying_token_multiplier": 1,
            "contract_size": Decimal("1"),
            "tick_size": Decimal("0.10"),
            "step_size": Decimal("0.001"),
            "min_qty": Decimal("0.001"),
            "max_qty": Decimal("1000.000"),
            "min_notional": Decimal("5.0"),
            "contract_type": "PERPETUAL",
            "market_status": "TRADING",
            "retrieval_utc": ensure_utc(datetime.datetime(2024, 1, 15, 0, 0, 0)),
        }

    def test_valid_info(self) -> None:
        info = ExchangeInfo(**self._base_info())
        self.assertIsInstance(info.tick_size, Decimal)
        self.assertIsInstance(info.step_size, Decimal)
        self.assertIsInstance(info.min_qty, Decimal)
        self.assertIsInstance(info.max_qty, Decimal)
        self.assertIsInstance(info.min_notional, Decimal)
        self.assertIsInstance(info.contract_size, Decimal)

    def test_1000pepe_info(self) -> None:
        data = self._base_info()
        data["symbol"] = "1000PEPE/USDT:USDT"
        data["exchange_base_unit"] = "1000PEPE"
        data["underlying_token"] = "PEPE"
        data["underlying_token_multiplier"] = 1000
        data["tick_size"] = Decimal("0.0000010")
        data["step_size"] = Decimal("100")
        data["min_qty"] = Decimal("100")
        info = ExchangeInfo(**data)
        self.assertEqual(info.instrument.exchange_base_unit, "1000PEPE")
        self.assertEqual(info.instrument.underlying_token, "PEPE")

    def test_decimal_coercion_from_string(self) -> None:
        data = self._base_info()
        data["tick_size"] = "0.10"
        info = ExchangeInfo(**data)
        self.assertIsInstance(info.tick_size, Decimal)
        self.assertEqual(info.tick_size, Decimal("0.10"))

    def test_multiplier_must_be_positive(self) -> None:
        data = self._base_info()
        data["underlying_token_multiplier"] = 0
        with self.assertRaises(PydanticValidationError):
            ExchangeInfo(**data)


class TestOhlcvRowFromDict(unittest.TestCase):
    """Test normalization of raw dict rows to OHLCVRow."""

    def test_decimal_values_converted_to_float(self) -> None:
        raw = {
            "symbol": "BTC/USDT:USDT",
            "open_utc": ensure_utc(datetime.datetime(2024, 1, 15, 10, 0, 0)),
            "close_utc": ensure_utc(datetime.datetime(2024, 1, 15, 11, 0, 0)),
            "tf_minutes": 60,
            "open": Decimal("45000.00"),
            "high": Decimal("45100.00"),
            "low": Decimal("44900.00"),
            "close": Decimal("45050.00"),
            "volume": Decimal("10.5"),
            "quote_volume": Decimal("472500.0"),
            "trade_count": 100,
        }
        row = ohlcv_row_from_dict(raw)
        self.assertIsInstance(row.open, float)
        self.assertIsInstance(row.volume, float)
        self.assertEqual(row.open, 45000.0)
        self.assertEqual(row.volume, 10.5)

    def test_naive_timestamps_converted_to_utc(self) -> None:
        raw = {
            "symbol": "BTC/USDT:USDT",
            "open_utc": datetime.datetime(2024, 1, 15, 10, 0, 0),
            "close_utc": datetime.datetime(2024, 1, 15, 11, 0, 0),
            "tf_minutes": 60,
            "open": 45000.0,
            "high": 45100.0,
            "low": 44900.0,
            "close": 45050.0,
            "volume": 10.5,
            "quote_volume": 472500.0,
            "trade_count": 100,
        }
        row = ohlcv_row_from_dict(raw)
        self.assertIsNotNone(row.open_utc.tzinfo)
        self.assertIsNotNone(row.close_utc.tzinfo)


if __name__ == "__main__":
    unittest.main()
