"""Funding rate data contracts for USD-M Futures.

Phase 1.0 — Task 1.8: Funding Rate Data & Backtest Accounting.

Funding rate events are distinct from OHLCV candles. They represent
periodic funding settlements between long and short position holders on
Binance USD-M perpetual contracts.

All timestamps are UTC-aware. Prices and rates are float (consistent with
the OHLCVRow precision conventions).
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

_UTC = datetime.timezone.utc


@dataclass(frozen=True)
class FundingRateEvent:
    """A single funding rate event from Binance USD-M Futures.

    Parameters
    ----------
    canonical_symbol : str
        Canonical Vexora symbol (e.g. "BTC/USDT:USDT").
    exchange_symbol : str
        Binance exchange symbol (e.g. "BTCUSDT").
    funding_time_utc : datetime.datetime
        The funding settlement timestamp (UTC-aware). This is when the
        funding payment is exchanged.
    funding_rate : float
        The funding rate for this period. Positive means longs pay
        shorts; negative means shorts pay longs.
    mark_price : float
        The mark price at funding time, used to compute funding notional.
    rate_type : str | None
        Optional rate type from the API (e.g. "PRECISE", "ESTIMATED").
        Historical records may not contain this field.
    """

    canonical_symbol: str
    exchange_symbol: str
    funding_time_utc: datetime.datetime
    funding_rate: float
    mark_price: float
    rate_type: str | None = None

    def __post_init__(self) -> None:
        if self.funding_time_utc.tzinfo is None:
            object.__setattr__(
                self,
                "funding_time_utc",
                self.funding_time_utc.replace(tzinfo=_UTC),
            )
        else:
            object.__setattr__(
                self,
                "funding_time_utc",
                self.funding_time_utc.astimezone(_UTC),
            )
        if not isinstance(self.funding_rate, (int, float)) or isinstance(
            self.funding_rate, bool
        ):
            raise ValueError("funding_rate must be a real number")
        if not isinstance(self.mark_price, (int, float)) or isinstance(
            self.mark_price, bool
        ):
            raise ValueError("mark_price must be a real number")
        if self.mark_price <= 0:
            raise ValueError("mark_price must be positive")


__all__: list[str] = ["FundingRateEvent"]
