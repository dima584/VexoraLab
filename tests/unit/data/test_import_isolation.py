"""AST-based import isolation test for vexora.quant and vexora.data.

This test uses ONLY Python 3.12 stdlib (ast, pathlib, unittest).
No packages need to be installed — it works in a bare Python environment.

What it checks
--------------
Scans every .py file under:
    src/vexora/quant/
    src/vexora/data/

Parses each file with ast.parse() and walks all import nodes:
    import X
    import X.Y
    from X import ...
    from X.Y import ...

Fails if any top-level module name matches the FORBIDDEN_IMPORTS set.

Why AST and not runtime import
-------------------------------
The packages being guarded against (telegram, ccxt, sqlalchemy, etc.) are
not installed in this environment. An AST check catches the violation at the
source level without requiring the forbidden packages to be present.
Scope: this test scans the direct import statements in each scanned source
file only. It does not trace complete transitive runtime dependencies — an
imported third-party package that itself imports a forbidden module would not
be flagged here.

Design note
-----------
Only the top-level module name is checked (the first component of a dotted
import path). This catches:
    import telegram             ← caught ("telegram")
    from telegram import Bot    ← caught ("telegram")
    import sqlalchemy.orm       ← caught ("sqlalchemy")
    from psycopg.rows import    ← caught ("psycopg")
"""

from __future__ import annotations

import ast
import pathlib
import sys
import unittest

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Root of the src layout (resolve relative to this test file's location)
_REPO_ROOT = pathlib.Path(__file__).parent.parent.parent.parent.resolve()
_SCAN_ROOTS = [
    _REPO_ROOT / "src" / "vexora" / "quant",
    _REPO_ROOT / "src" / "vexora" / "data",
]

# Modules whose top-level name must never appear in vexora.quant or vexora.data
FORBIDDEN_IMPORTS: frozenset[str] = frozenset({
    # Messaging / notifications
    "telegram",
    # Live trading execution
    "executor",
    # Database (stdlib — forbidden in quant/data layer)
    "sqlite3",
    # Legacy config from original trading bot
    "config",
    # Async HTTP clients
    "aiohttp",
    # Exchange connectivity
    "ccxt",
    # Synchronous HTTP clients
    "requests",
    # Legacy market data
    "yfinance",
    # Web framework
    "fastapi",
    # ORM / database
    "sqlalchemy",
    "alembic",
    "psycopg",
    # Cache / task queue
    "redis",
    "arq",
    # NOTE: pandas is allowed only via the [legacy-import] optional extra,
    # which provides the _RestrictedLegacyUnpickler adapter.
    # It is NOT forbidden here because the adapter module lives in a
    # sub-package that is conditionally imported.
    # Add "pandas" here once the adapter sub-package boundary is established.
})


# ---------------------------------------------------------------------------
# AST scanner
# ---------------------------------------------------------------------------


def _collect_top_level_imports(source: str, filepath: pathlib.Path) -> list[tuple[int, str]]:
    """Parse source and return (lineno, top_level_module) for every import.

    Returns an empty list if the file cannot be parsed (parse error is
    reported as a test failure by the caller).
    """
    try:
        tree = ast.parse(source, filename=str(filepath))
    except SyntaxError as exc:
        raise SyntaxError(f"Cannot parse {filepath}: {exc}") from exc

    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                found.append((node.lineno, top))
        elif isinstance(node, ast.ImportFrom):
            # from . import X  → module is None (relative) — skip
            if node.module is not None:
                top = node.module.split(".")[0]
                found.append((node.lineno, top))
    return found


def scan_directory(root: pathlib.Path) -> list[tuple[pathlib.Path, int, str]]:
    """Walk root recursively and return all forbidden imports found.

    Returns list of (filepath, lineno, module_name) tuples.
    """
    violations: list[tuple[pathlib.Path, int, str]] = []
    if not root.exists():
        # Directory doesn't exist yet — that is fine for a skeleton phase.
        return violations

    for py_file in sorted(root.rglob("*.py")):
        source = py_file.read_text(encoding="utf-8")
        for lineno, module in _collect_top_level_imports(source, py_file):
            if module in FORBIDDEN_IMPORTS:
                violations.append((py_file, lineno, module))

    return violations


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------


class TestImportIsolation(unittest.TestCase):
    """Verify that vexora.quant and vexora.data never import forbidden modules."""

    def test_scan_roots_exist_or_are_empty_skeleton(self) -> None:
        """Scan roots must exist (even if empty during skeleton phase)."""
        for root in _SCAN_ROOTS:
            self.assertTrue(
                root.exists(),
                f"Expected scan root to exist: {root}\n"
                f"Repo root resolved to: {_REPO_ROOT}",
            )

    def test_no_forbidden_imports_in_quant(self) -> None:
        """vexora.quant must not import any forbidden module."""
        root = _REPO_ROOT / "src" / "vexora" / "quant"
        violations = scan_directory(root)
        self._assert_no_violations(violations, root)

    def test_no_forbidden_imports_in_data(self) -> None:
        """vexora.data must not import any forbidden module."""
        root = _REPO_ROOT / "src" / "vexora" / "data"
        violations = scan_directory(root)
        self._assert_no_violations(violations, root)

    def test_forbidden_set_is_non_empty(self) -> None:
        """Sanity check: the forbidden set must not be accidentally cleared."""
        self.assertGreater(
            len(FORBIDDEN_IMPORTS),
            5,
            "FORBIDDEN_IMPORTS set appears unexpectedly small — check for accidental edits.",
        )

    def test_forbidden_set_contains_critical_modules(self) -> None:
        """Spot-check that critical modules are in the forbidden set."""
        critical = {"telegram", "sqlite3", "sqlalchemy", "fastapi", "redis", "ccxt"}
        missing = critical - FORBIDDEN_IMPORTS
        self.assertFalse(
            missing,
            f"Critical modules missing from FORBIDDEN_IMPORTS: {missing}",
        )

    def test_fixtures_use_only_stdlib(self) -> None:
        """The fixtures.py file itself must not import any third-party package.

        This ensures the test suite is runnable without installing any packages.
        Allowed: stdlib modules (datetime, decimal, typing, __future__).
        """
        fixtures_path = pathlib.Path(__file__).parent / "fixtures.py"
        self.assertTrue(fixtures_path.exists(), f"fixtures.py not found at {fixtures_path}")

        # Known stdlib modules used in fixtures.py
        stdlib_allowed = {
            "__future__",
            "datetime",
            "decimal",
            "typing",
        }

        source = fixtures_path.read_text(encoding="utf-8")
        imports = _collect_top_level_imports(source, fixtures_path)

        third_party: list[tuple[int, str]] = []
        for lineno, module in imports:
            if module not in stdlib_allowed:
                third_party.append((lineno, module))

        self.assertFalse(
            third_party,
            "fixtures.py must use only stdlib. Found third-party or unexpected imports:\n"
            + "\n".join(f"  line {ln}: {mod}" for ln, mod in third_party),
        )

    def _assert_no_violations(
        self,
        violations: list[tuple[pathlib.Path, int, str]],
        root: pathlib.Path,
    ) -> None:
        if not violations:
            return
        lines = [f"Forbidden imports found under {root}:"]
        for filepath, lineno, module in violations:
            rel = filepath.relative_to(_REPO_ROOT)
            lines.append(f"  {rel}:{lineno}  import '{module}'")
        self.fail("\n".join(lines))


# ---------------------------------------------------------------------------
# Additional integration-style checks (stdlib only)
# ---------------------------------------------------------------------------


class TestFixtureIntegrity(unittest.TestCase):
    """Verify that the synthetic fixtures produce valid, internally-consistent data."""

    def setUp(self) -> None:
        # Import fixtures lazily inside test so we detect import errors clearly
        import importlib.util
        fixtures_path = pathlib.Path(__file__).parent / "fixtures.py"
        spec = importlib.util.spec_from_file_location("fixtures", fixtures_path)
        assert spec is not None and spec.loader is not None
        self._fixtures = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self._fixtures)  # type: ignore[union-attr]

    def test_btc_ohlcv_count(self) -> None:
        rows = self._fixtures.make_btc_ohlcv_rows(n=5)
        self.assertEqual(len(rows), 5)

    def test_1000pepe_ohlcv_count(self) -> None:
        rows = self._fixtures.make_1000pepe_ohlcv_rows(n=8)
        self.assertEqual(len(rows), 8)

    def test_btc_ohlcv_symbol(self) -> None:
        rows = self._fixtures.make_btc_ohlcv_rows(n=1)
        self.assertEqual(rows[0]["symbol"], "BTC/USDT:USDT")

    def test_1000pepe_ohlcv_symbol(self) -> None:
        rows = self._fixtures.make_1000pepe_ohlcv_rows(n=1)
        self.assertEqual(rows[0]["symbol"], "1000PEPE/USDT:USDT")

    def test_btc_timestamps_are_utc(self) -> None:
        import datetime
        rows = self._fixtures.make_btc_ohlcv_rows(n=3)
        for row in rows:
            self.assertIsNotNone(row["open_utc"].tzinfo)
            self.assertEqual(row["open_utc"].tzinfo, datetime.timezone.utc)

    def test_btc_timestamps_monotonic(self) -> None:
        rows = self._fixtures.make_btc_ohlcv_rows(n=10)
        times = [r["open_utc"] for r in rows]
        self.assertEqual(times, sorted(times), "open_utc values must be strictly ascending")
        # Also check no duplicates
        self.assertEqual(len(times), len(set(times)), "No duplicate open_utc values")

    def test_1000pepe_timestamps_monotonic(self) -> None:
        rows = self._fixtures.make_1000pepe_ohlcv_rows(n=10)
        times = [r["open_utc"] for r in rows]
        self.assertEqual(times, sorted(times))
        self.assertEqual(len(times), len(set(times)))

    def test_btc_ohlc_relationships(self) -> None:
        from decimal import Decimal
        rows = self._fixtures.make_btc_ohlcv_rows(n=10)
        for i, row in enumerate(rows):
            self.assertGreaterEqual(
                row["high"], row["open"], f"Row {i}: high < open"
            )
            self.assertGreaterEqual(
                row["high"], row["close"], f"Row {i}: high < close"
            )
            self.assertLessEqual(
                row["low"], row["open"], f"Row {i}: low > open"
            )
            self.assertLessEqual(
                row["low"], row["close"], f"Row {i}: low > close"
            )
            self.assertGreaterEqual(
                row["high"], row["low"], f"Row {i}: high < low"
            )
            self.assertGreaterEqual(
                row["volume"], Decimal(0), f"Row {i}: negative volume"
            )

    def test_1000pepe_ohlc_relationships(self) -> None:
        from decimal import Decimal
        rows = self._fixtures.make_1000pepe_ohlcv_rows(n=10)
        for i, row in enumerate(rows):
            self.assertGreaterEqual(row["high"], row["open"], f"Row {i}: high < open")
            self.assertGreaterEqual(row["high"], row["close"], f"Row {i}: high < close")
            self.assertLessEqual(row["low"], row["open"], f"Row {i}: low > open")
            self.assertLessEqual(row["low"], row["close"], f"Row {i}: low > close")
            self.assertGreaterEqual(row["high"], row["low"], f"Row {i}: high < low")
            self.assertGreaterEqual(row["volume"], Decimal(0), f"Row {i}: negative volume")

    def test_btc_prices_use_decimal(self) -> None:
        from decimal import Decimal
        rows = self._fixtures.make_btc_ohlcv_rows(n=1)
        row = rows[0]
        for field in ("open", "high", "low", "close", "volume", "quote_volume"):
            self.assertIsInstance(
                row[field], Decimal,
                f"Field '{field}' should be Decimal, got {type(row[field]).__name__}",
            )

    def test_1000pepe_prices_use_decimal(self) -> None:
        from decimal import Decimal
        rows = self._fixtures.make_1000pepe_ohlcv_rows(n=1)
        row = rows[0]
        for field in ("open", "high", "low", "close", "volume", "quote_volume"):
            self.assertIsInstance(row[field], Decimal, f"Field '{field}' should be Decimal")

    def test_btc_exchange_info_decimal_fields(self) -> None:
        from decimal import Decimal
        info = self._fixtures.make_btc_exchange_info()
        for field in ("tick_size", "step_size", "min_qty", "max_qty", "min_notional", "contract_size"):
            self.assertIsInstance(
                info[field], Decimal,
                f"Exchange info field '{field}' should be Decimal",
            )

    def test_1000pepe_exchange_info_identity(self) -> None:
        info = self._fixtures.make_1000pepe_exchange_info()
        self.assertEqual(info["exchange_base_unit"], "1000PEPE")
        self.assertEqual(info["underlying_token"], "PEPE")
        self.assertEqual(info["underlying_token_multiplier"], 1000)
        # Symbol must be preserved exactly
        self.assertEqual(info["symbol"], "1000PEPE/USDT:USDT")

    def test_btc_candle_continuity(self) -> None:
        """Each candle's open must equal the previous candle's close."""
        from decimal import Decimal
        rows = self._fixtures.make_btc_ohlcv_rows(n=5)
        for i in range(1, len(rows)):
            self.assertEqual(
                rows[i]["open"], rows[i - 1]["close"],
                f"Row {i} open != row {i-1} close (candle continuity broken)",
            )

    def test_1000pepe_candle_continuity(self) -> None:
        rows = self._fixtures.make_1000pepe_ohlcv_rows(n=5)
        for i in range(1, len(rows)):
            self.assertEqual(rows[i]["open"], rows[i - 1]["close"])

    def test_duplicate_fixture_has_duplicate_timestamp(self) -> None:
        rows = self._fixtures.make_ohlcv_with_duplicate()
        times = [r["open_utc"] for r in rows]
        self.assertEqual(len(times) - len(set(times)), 1, "Expected exactly 1 duplicate timestamp")

    def test_gap_fixture_has_fewer_candles(self) -> None:
        rows = self._fixtures.make_ohlcv_with_gap()
        self.assertEqual(len(rows), 4, "Gap fixture should have 4 rows (5 - 1 missing)")

    def test_invalid_ohlc_fixture_has_high_less_than_low(self) -> None:
        row = self._fixtures.make_ohlcv_with_invalid_ohlc()
        self.assertLess(row["high"], row["low"], "Expected high < low in invalid OHLC fixture")

    def test_negative_volume_fixture(self) -> None:
        from decimal import Decimal
        row = self._fixtures.make_ohlcv_with_negative_volume()
        self.assertLess(row["volume"], Decimal(0))

    def test_n_zero_raises(self) -> None:
        with self.assertRaises(ValueError):
            self._fixtures.make_btc_ohlcv_rows(n=0)
        with self.assertRaises(ValueError):
            self._fixtures.make_1000pepe_ohlcv_rows(n=0)

    def test_custom_start_utc(self) -> None:
        import datetime
        custom_start = datetime.datetime(2023, 6, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
        rows = self._fixtures.make_btc_ohlcv_rows(n=3, start_utc=custom_start)
        self.assertEqual(rows[0]["open_utc"], custom_start)

    def test_custom_tf_minutes(self) -> None:
        import datetime
        rows = self._fixtures.make_btc_ohlcv_rows(n=2, tf_minutes=15)
        expected_gap = datetime.timedelta(minutes=15)
        self.assertEqual(rows[1]["open_utc"] - rows[0]["open_utc"], expected_gap)
        self.assertEqual(rows[0]["tf_minutes"], 15)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
