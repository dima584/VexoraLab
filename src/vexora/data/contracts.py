"""OHLCV and instrument contracts using Pydantic v2 models.

Financial precision policy (per README):
- OHLCV market-series prices and volume columns use Float64 (float).
- Exchange metadata and exact contract/order constraints use decimal.Decimal.
- All timestamps are UTC-aware.
"""

from __future__ import annotations

import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .errors import ValidationError
from .symbols import InstrumentIdentity, get_instrument
from .timestamps import ensure_utc, is_utc_aware, validate_timeframe

_UTC = datetime.timezone.utc


class OHLCVRow(BaseModel):
    """A single validated OHLCV candle row.

    Numeric price/volume fields are float (Float64 in Arrow/Parquet).
    Timestamps are UTC-aware datetimes.
    close_utc must equal open_utc + tf_minutes (half-open interval).
    """

    model_config = ConfigDict(
        frozen=True,
        validate_assignment=False,
    )

    symbol: str
    open_utc: datetime.datetime
    close_utc: datetime.datetime
    tf_minutes: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    trade_count: int

    @field_validator("open_utc", "close_utc", mode="before")
    @classmethod
    def _ensure_utc(cls, v: datetime.datetime) -> datetime.datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=_UTC)
        return v.astimezone(_UTC)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, v: str) -> str:
        get_instrument(v)  # raises SymbolError if unknown
        return v

    @field_validator("tf_minutes")
    @classmethod
    def _validate_tf(cls, v: int) -> int:
        validate_timeframe(v)
        return v

    @field_validator("trade_count")
    @classmethod
    def _validate_trade_count(cls, v: int) -> int:
        if v < 0:
            raise ValueError("trade_count must be non-negative")
        return v

    @field_validator("volume", "quote_volume")
    @classmethod
    def _validate_non_negative(cls, v: float) -> float:
        if v < 0:
            raise ValueError("volume and quote_volume must be non-negative")
        return v

    @model_validator(mode="after")
    def _validate_close_after_open(self) -> "OHLCVRow":
        expected_close = self.open_utc + datetime.timedelta(minutes=self.tf_minutes)
        if self.close_utc != expected_close:
            raise ValueError(
                f"close_utc {self.close_utc} != open_utc + tf_minutes ({expected_close})"
            )
        return self

    @model_validator(mode="after")
    def _validate_ohlc_relationships(self) -> "OHLCVRow":
        if self.high < self.open:
            raise ValueError("high must be >= open")
        if self.high < self.close:
            raise ValueError("high must be >= close")
        if self.low > self.open:
            raise ValueError("low must be <= open")
        if self.low > self.close:
            raise ValueError("low must be <= close")
        if self.high < self.low:
            raise ValueError("high must be >= low")
        return self

    @property
    def is_closed(self) -> bool:
        """Return True if the candle's close_time has passed (UTC now)."""
        from .timestamps import utc_now

        return self.close_utc <= utc_now()


class ExchangeInfo(BaseModel):
    """Exchange metadata and instrument specification.

    All constraint fields use decimal.Decimal — never binary float.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    exchange_base_unit: str
    underlying_token: str
    underlying_token_multiplier: int
    contract_size: Decimal
    tick_size: Decimal
    step_size: Decimal
    min_qty: Decimal
    max_qty: Decimal
    min_notional: Decimal
    contract_type: str
    market_status: str
    retrieval_utc: datetime.datetime

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, v: str) -> str:
        get_instrument(v)
        return v

    @field_validator(
        "contract_size", "tick_size", "step_size", "min_qty", "max_qty", "min_notional",
        mode="before",
    )
    @classmethod
    def _coerce_decimal(cls, v: object) -> Decimal:
        if isinstance(v, Decimal):
            return v
        return Decimal(str(v))

    @field_validator("underlying_token_multiplier")
    @classmethod
    def _validate_multiplier(cls, v: int) -> int:
        if v < 1:
            raise ValueError("underlying_token_multiplier must be >= 1")
        return v

    @field_validator("retrieval_utc", mode="before")
    @classmethod
    def _ensure_retrieval_utc(cls, v: datetime.datetime) -> datetime.datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=_UTC)
        return v.astimezone(_UTC)

    @property
    def instrument(self) -> InstrumentIdentity:
        """Return the InstrumentIdentity for this symbol."""
        return get_instrument(self.symbol)


def ohlcv_row_from_dict(data: dict) -> OHLCVRow:
    """Normalize a raw OHLCV dict (e.g. from fixtures) into an OHLCVRow.

    Decimal price/volume values are coerced to float (Float64).
    Timestamps are ensured UTC-aware.
    """
    row = dict(data)
    for field in ("open", "high", "low", "close", "volume", "quote_volume"):
        if field in row and isinstance(row[field], Decimal):
            row[field] = float(row[field])
    row["open_utc"] = ensure_utc(row["open_utc"])
    row["close_utc"] = ensure_utc(row["close_utc"])
    return OHLCVRow(**row)


__all__: list[str] = [
    "OHLCVRow",
    "ExchangeInfo",
    "ohlcv_row_from_dict",
]
