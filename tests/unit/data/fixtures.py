"""Synthetic test fixtures for Vexora data unit tests.

All fixtures use ONLY Python 3.12 stdlib — no polars, pyarrow, duckdb,
pandas or numpy. This keeps the test suite runnable in a bare Python
environment without any installed packages.

Fixture functions return plain Python dicts and lists so they can be
consumed by unit tests before the actual Pydantic models exist in
subsequent tasks.

Conventions
-----------
- All timestamps are UTC, timezone-aware datetime objects.
- OHLCV values are decimal.Decimal for financial precision.
- Candle intervals are expressed in minutes (integer).
- Candle timestamps are the OPEN time (closed candle: open_time + interval).
- Symbols use the Vexora canonical form: "BTC/USDT:USDT", "1000PEPE/USDT:USDT".
"""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_UTC = datetime.timezone.utc

# Canonical symbol identifiers (Vexora form)
SYMBOL_BTC = "BTC/USDT:USDT"
SYMBOL_1000PEPE = "1000PEPE/USDT:USDT"

# ---------------------------------------------------------------------------
# Instrument specification fixtures
# ---------------------------------------------------------------------------


def make_btc_exchange_info() -> dict[str, Any]:
    """Return a dict representing the BTC/USDT:USDT instrument specification.

    Financial precision: all lot/tick fields use decimal.Decimal.
    No binary float is used for exchange constraints.

    Fields
    ------
    exchange_base_unit          Binance base asset as traded (string).
    underlying_token            The actual underlying token (string).
    underlying_token_multiplier Scaling factor between base unit and token.
    contract_size               Contract size in base units (Decimal).
    tick_size                   Minimum price increment (Decimal).
    step_size                   Minimum quantity increment (Decimal).
    min_qty                     Minimum order quantity (Decimal).
    max_qty                     Maximum order quantity (Decimal).
    min_notional                Minimum notional value in USDT (Decimal).
    contract_type               Binance contract type string.
    market_status               Exchange status string.
    retrieval_utc               When these specs were fetched (UTC datetime).
    """
    return {
        "symbol": SYMBOL_BTC,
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
        "retrieval_utc": datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC),
    }


def make_1000pepe_exchange_info() -> dict[str, Any]:
    """Return a dict representing the 1000PEPE/USDT:USDT instrument specification.

    Critical identity note
    ----------------------
    exchange_base_unit = "1000PEPE" — this is the Binance-quoted base.
    underlying_token   = "PEPE"     — the actual underlying ERC-20 token.
    underlying_token_multiplier = 1000
        One contract unit of "1000PEPE" corresponds to 1000 actual PEPE tokens.

    Prices and volumes from the exchange are stored UNSCALED.
    No automatic scaling is applied. The multiplier is metadata only.

    Symbol identity: "1000PEPE/USDT:USDT" is preserved exactly.
    It must NEVER be silently mapped to "PEPEUSDT" Spot or any other alias.
    """
    return {
        "symbol": SYMBOL_1000PEPE,
        "exchange_base_unit": "1000PEPE",
        "underlying_token": "PEPE",
        "underlying_token_multiplier": 1000,
        "contract_size": Decimal("1"),
        "tick_size": Decimal("0.0000010"),
        "step_size": Decimal("100"),
        "min_qty": Decimal("100"),
        "max_qty": Decimal("10000000"),
        "min_notional": Decimal("5.0"),
        "contract_type": "PERPETUAL",
        "market_status": "TRADING",
        "retrieval_utc": datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC),
    }


# ---------------------------------------------------------------------------
# OHLCV candle row builders
# ---------------------------------------------------------------------------


def _make_ohlcv_row(
    *,
    symbol: str,
    open_utc: datetime.datetime,
    tf_minutes: int,
    open_: Decimal,
    high: Decimal,
    low: Decimal,
    close: Decimal,
    volume: Decimal,
    quote_volume: Decimal,
    trade_count: int,
) -> dict[str, Any]:
    """Build a single canonical OHLCV row dict.

    Fields
    ------
    symbol          Vexora canonical symbol string.
    open_utc        Candle open timestamp (UTC, timezone-aware).
    close_utc       Candle close timestamp = open_utc + tf_minutes (exclusive).
    tf_minutes      Timeframe in minutes (integer).
    open            Opening price (Decimal).
    high            Session high (Decimal).
    low             Session low (Decimal).
    close           Closing price (Decimal).
    volume          Base asset volume (Decimal).
    quote_volume    Quote asset volume in USDT (Decimal).
    trade_count     Number of trades in the candle (int).
    """
    assert open_utc.tzinfo is not None, "open_utc must be timezone-aware"
    assert high >= open_ and high >= close, "high must be >= open and close"
    assert low <= open_ and low <= close, "low must be <= open and close"
    assert high >= low, "high must be >= low"
    assert volume >= Decimal(0), "volume must be non-negative"
    assert quote_volume >= Decimal(0), "quote_volume must be non-negative"
    assert trade_count >= 0, "trade_count must be non-negative"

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


def make_btc_ohlcv_rows(
    n: int = 10,
    *,
    start_utc: datetime.datetime | None = None,
    tf_minutes: int = 60,
) -> list[dict[str, Any]]:
    """Generate n synthetic BTC/USDT:USDT OHLCV candle rows.

    Prices are deterministic and plausible (around 45 000 USDT).
    Each candle's open equals the previous candle's close.
    Candle timestamps are strictly monotonic with no gaps or duplicates.

    Parameters
    ----------
    n           Number of candles to generate (must be >= 1).
    start_utc   Open timestamp of the first candle. Defaults to
                2024-01-15 00:00:00 UTC (a known stable date with no
                special market events, chosen for reproducibility).
    tf_minutes  Timeframe in minutes (default: 60).

    Returns
    -------
    list[dict]  List of OHLCV row dicts ordered by open_utc ascending.
    """
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")

    if start_utc is None:
        start_utc = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)

    rows: list[dict[str, Any]] = []
    base_price = Decimal("45000.00")
    # Deterministic small price moves: +1% per candle body for variety
    price_step = Decimal("50.00")

    current_open = base_price
    current_time = start_utc

    for i in range(n):
        close = current_open + price_step * (1 if i % 2 == 0 else -1)
        high = max(current_open, close) + Decimal("100.00")
        low = min(current_open, close) - Decimal("80.00")
        volume = Decimal("123.456") + Decimal(i)
        quote_volume = volume * ((current_open + close) / 2)

        rows.append(
            _make_ohlcv_row(
                symbol=SYMBOL_BTC,
                open_utc=current_time,
                tf_minutes=tf_minutes,
                open_=current_open,
                high=high,
                low=low,
                close=close,
                volume=volume,
                quote_volume=quote_volume,
                trade_count=1000 + i * 10,
            )
        )
        current_open = close
        current_time += datetime.timedelta(minutes=tf_minutes)

    return rows


def make_1000pepe_ohlcv_rows(
    n: int = 10,
    *,
    start_utc: datetime.datetime | None = None,
    tf_minutes: int = 60,
) -> list[dict[str, Any]]:
    """Generate n synthetic 1000PEPE/USDT:USDT OHLCV candle rows.

    Important: prices and volumes are UNSCALED (as quoted by Binance).
    The underlying_token_multiplier=1000 is METADATA only — the values
    here represent what the exchange returns, not token-adjusted values.

    Prices are deterministic and plausible (around 0.0100 USDT per 1000PEPE).
    Each candle's open equals the previous candle's close.

    Parameters
    ----------
    n           Number of candles to generate (must be >= 1).
    start_utc   Open timestamp of the first candle. Defaults to
                2024-01-15 00:00:00 UTC.
    tf_minutes  Timeframe in minutes (default: 60).

    Returns
    -------
    list[dict]  List of OHLCV row dicts ordered by open_utc ascending.
    """
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")

    if start_utc is None:
        start_utc = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)

    rows: list[dict[str, Any]] = []
    base_price = Decimal("0.0100000")
    price_step = Decimal("0.0000100")

    current_open = base_price
    current_time = start_utc

    for i in range(n):
        close = current_open + price_step * (1 if i % 2 == 0 else -1)
        high = max(current_open, close) + Decimal("0.0000050")
        low = min(current_open, close) - Decimal("0.0000040")
        # Volume in 1000PEPE units (step_size=100, so multiples of 100)
        volume = Decimal("100000") + Decimal(i * 100)
        quote_volume = volume * ((current_open + close) / 2)

        rows.append(
            _make_ohlcv_row(
                symbol=SYMBOL_1000PEPE,
                open_utc=current_time,
                tf_minutes=tf_minutes,
                open_=current_open,
                high=high,
                low=low,
                close=close,
                volume=volume,
                quote_volume=quote_volume,
                trade_count=5000 + i * 20,
            )
        )
        current_open = close
        current_time += datetime.timedelta(minutes=tf_minutes)

    return rows


# ---------------------------------------------------------------------------
# Edge-case fixtures for validation tests
# ---------------------------------------------------------------------------


def make_ohlcv_with_duplicate(symbol: str = SYMBOL_BTC) -> list[dict[str, Any]]:
    """Return 3 candles where the second and third share the same open_utc.

    Used to test duplicate-candle detection logic.
    """
    rows = make_btc_ohlcv_rows(n=3, tf_minutes=60) if symbol == SYMBOL_BTC \
        else make_1000pepe_ohlcv_rows(n=3, tf_minutes=60)
    # Duplicate: set row[2] open_utc == row[1] open_utc
    duplicate_time = rows[1]["open_utc"]
    rows[2] = dict(rows[2])
    rows[2]["open_utc"] = duplicate_time
    rows[2]["close_utc"] = duplicate_time + datetime.timedelta(minutes=rows[2]["tf_minutes"])
    return rows


def make_ohlcv_with_gap(symbol: str = SYMBOL_BTC, gap_index: int = 2) -> list[dict[str, Any]]:
    """Return 5 candles with a missing candle at gap_index.

    Used to test gap-detection logic. The returned list has 4 rows
    (candles 0, 1, 3, 4) with a gap between index 1 and 3.
    """
    rows = make_btc_ohlcv_rows(n=5, tf_minutes=60) if symbol == SYMBOL_BTC \
        else make_1000pepe_ohlcv_rows(n=5, tf_minutes=60)
    # Remove the candle at gap_index to create a gap
    return [r for i, r in enumerate(rows) if i != gap_index]


def make_ohlcv_with_invalid_ohlc(symbol: str = SYMBOL_BTC) -> dict[str, Any]:
    """Return a single candle row where high < low (invalid OHLC relationship).

    NOTE: this fixture bypasses the assertions in _make_ohlcv_row intentionally.
    It is built directly to represent data that should fail validation.
    Used to test OHLCV integrity check logic.
    """
    start_utc = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
    return {
        "symbol": symbol,
        "open_utc": start_utc,
        "close_utc": start_utc + datetime.timedelta(hours=1),
        "tf_minutes": 60,
        "open": Decimal("100.00"),
        "high": Decimal("90.00"),   # INVALID: high < low
        "low": Decimal("95.00"),
        "close": Decimal("98.00"),
        "volume": Decimal("10.0"),
        "quote_volume": Decimal("980.0"),
        "trade_count": 50,
    }


def make_ohlcv_with_negative_volume(symbol: str = SYMBOL_BTC) -> dict[str, Any]:
    """Return a single candle with negative volume (invalid).

    Used to test volume non-negativity validation.
    """
    start_utc = datetime.datetime(2024, 1, 15, 0, 0, 0, tzinfo=_UTC)
    return {
        "symbol": symbol,
        "open_utc": start_utc,
        "close_utc": start_utc + datetime.timedelta(hours=1),
        "tf_minutes": 60,
        "open": Decimal("45000.00"),
        "high": Decimal("45100.00"),
        "low": Decimal("44900.00"),
        "close": Decimal("45050.00"),
        "volume": Decimal("-1.0"),   # INVALID
        "quote_volume": Decimal("45000000.0"),
        "trade_count": 500,
    }
