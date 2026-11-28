"""Unit tests for vexora.data.symbols — instrument identity and legacy symbol provenance."""

from __future__ import annotations

import unittest

from vexora.data.errors import SymbolError
from vexora.data.symbols import (
    InstrumentIdentity,
    get_instrument,
    is_known_symbol,
    resolve_legacy_alias,
    sanitize_symbol_for_path,
)


class TestInstrumentIdentity(unittest.TestCase):
    """Test InstrumentIdentity dataclass."""

    def test_btc_identity(self) -> None:
        inst = get_instrument("BTC/USDT:USDT")
        self.assertEqual(inst.symbol, "BTC/USDT:USDT")
        self.assertEqual(inst.exchange_base_unit, "BTC")
        self.assertEqual(inst.underlying_token, "BTC")
        self.assertEqual(inst.underlying_token_multiplier, 1)

    def test_1000pepe_identity(self) -> None:
        inst = get_instrument("1000PEPE/USDT:USDT")
        self.assertEqual(inst.symbol, "1000PEPE/USDT:USDT")
        self.assertEqual(inst.exchange_base_unit, "1000PEPE")
        self.assertEqual(inst.underlying_token, "PEPE")
        self.assertEqual(inst.underlying_token_multiplier, 1000)

    def test_identity_is_immutable(self) -> None:
        inst = get_instrument("BTC/USDT:USDT")
        with self.assertRaises(AttributeError):
            inst.symbol = "CHANGED"


class TestSymbolLookup(unittest.TestCase):
    """Test canonical symbol lookup (exact match only, no aliasing)."""

    def test_known_symbols(self) -> None:
        self.assertTrue(is_known_symbol("BTC/USDT:USDT"))
        self.assertTrue(is_known_symbol("1000PEPE/USDT:USDT"))

    def test_unknown_symbol_raises(self) -> None:
        with self.assertRaises(SymbolError):
            get_instrument("PEPEUSDT")  # not canonical, not resolved silently

    def test_unknown_symbol_returns_error(self) -> None:
        with self.assertRaises(SymbolError) as ctx:
            get_instrument("UNKNOWN/USDT:USDT")
        self.assertIn("UNKNOWN/USDT:USDT", str(ctx.exception))

    def test_case_sensitive(self) -> None:
        with self.assertRaises(SymbolError):
            get_instrument("btc/usdt:usdt")  # lowercase should not match


class TestLegacyAliases(unittest.TestCase):
    """Test legacy symbol aliases with explicit provenance."""

    def test_btcusdt_alias(self) -> None:
        info = resolve_legacy_alias("BTCUSDT")
        self.assertEqual(info["canonical"], "BTC/USDT:USDT")
        self.assertIn("source_provenance", info)
        self.assertIn("note", info)

    def test_pepeusdt_alias(self) -> None:
        info = resolve_legacy_alias("PEPEUSDT")
        self.assertEqual(info["canonical"], "1000PEPE/USDT:USDT")
        self.assertIn("source_provenance", info)
        self.assertIn("note", info)

    def test_unknown_alias_raises(self) -> None:
        with self.assertRaises(SymbolError):
            resolve_legacy_alias("UNKNOWN")


class TestSanitizeSymbolForPath(unittest.TestCase):
    """Test filesystem-safe symbol sanitization."""

    def test_btc_symbol(self) -> None:
        self.assertEqual(sanitize_symbol_for_path("BTC/USDT:USDT"), "BTC_USDT_USDT")

    def test_pepe_symbol(self) -> None:
        self.assertEqual(
            sanitize_symbol_for_path("1000PEPE/USDT:USDT"), "1000PEPE_USDT_USDT"
        )

    def test_no_special_chars_unchanged(self) -> None:
        self.assertEqual(sanitize_symbol_for_path("BTCUSDT"), "BTCUSDT")


if __name__ == "__main__":
    unittest.main()
