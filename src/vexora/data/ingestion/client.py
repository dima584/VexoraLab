"""Binance USD-M Futures public REST market data client.

Phase 1.0 — Task 1.5: Binance USD-M Historical Data Ingestion.

Uses only the Python standard library (``urllib.request``). No API keys,
no private endpoints, no trading operations.

Endpoints used
--------------
- GET /fapi/v1/klines — candlestick data
- GET /fapi/v1/exchangeInfo — symbol/interval validation
- GET /fapi/v1/time — server time (for candle completion checks)
"""

from __future__ import annotations

import datetime
import json
import math
import time
import urllib.error
import urllib.request
from typing import Any

from .errors import (
    BinanceClientError,
    BinanceIPBanError,
    BinanceIntervalError,
    BinanceRateLimitError,
    BinanceSymbolError,
)

_BASE_URL = "https://fapi.binance.com"
_KLINE_PATH = "/fapi/v1/klines"
_EXCHANGE_INFO_PATH = "/fapi/v1/exchangeInfo"
_SERVER_TIME_PATH = "/fapi/v1/time"

# Binance USD-M Futures intervals -> minutes.
# Source: Binance API docs (fapi/v1/klines interval param).
_SUPPORTED_INTERVALS: dict[str, int] = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "2h": 120,
    "4h": 240,
    "6h": 360,
    "8h": 480,
    "12h": 720,
    "1d": 1440,
    "3d": 4320,
    "1w": 10080,
    "1M": 43200,
}

_DEFAULT_TIMEOUT = 30.0
_MAX_RETRIES = 5
_INITIAL_BACKOFF_SECONDS = 1.0
_MAX_BACKOFF_SECONDS = 60.0


def interval_to_minutes(interval: str) -> int:
    """Map a Binance interval string to minutes.

    Raises BinanceIntervalError for unsupported intervals.
    """
    if interval not in _SUPPORTED_INTERVALS:
        raise BinanceIntervalError(
            f"Unsupported Binance interval: {interval!r}. "
            f"Supported intervals: {sorted(_SUPPORTED_INTERVALS)}"
        )
    return _SUPPORTED_INTERVALS[interval]


def minutes_to_interval(tf_minutes: int) -> str:
    """Map an internal timeframe (minutes) to a Binance interval string.

    Raises BinanceIntervalError if no exact Binance interval matches.
    """
    for interval, minutes in _SUPPORTED_INTERVALS.items():
        if minutes == tf_minutes:
            return interval
    raise BinanceIntervalError(
        f"No Binance interval equals {tf_minutes} minutes. "
        f"Supported minutes: {sorted(_SUPPORTED_INTERVALS.values())}"
    )


class BinanceRestClient:
    """Thin client for Binance USD-M Futures public market data.

    Parameters
    ----------
    base_url : str
        Base URL for the Binance API (default: https://fapi.binance.com).
    timeout_seconds : float
        Per-request connection/read timeout in seconds.
    max_retries : int
        Maximum number of retries for transient errors and HTTP 429.
    initial_backoff_seconds : float
        Initial exponential backoff delay (seconds).
    max_backoff_seconds : float
        Cap on exponential backoff delay (seconds).
    """

    def __init__(
        self,
        *,
        base_url: str = _BASE_URL,
        timeout_seconds: float = _DEFAULT_TIMEOUT,
        max_retries: int = _MAX_RETRIES,
        initial_backoff_seconds: float = _INITIAL_BACKOFF_SECONDS,
        max_backoff_seconds: float = _MAX_BACKOFF_SECONDS,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._initial_backoff = initial_backoff_seconds
        self._max_backoff = max_backoff_seconds

    # ------------------------------------------------------------------
    # Low-level HTTP with retry / backoff
    # ------------------------------------------------------------------
    def _request(
        self,
        path: str,
        params: dict[str, str] | None = None,
    ) -> Any:
        """Perform a GET request with bounded retries and exponential backoff.

        Returns the parsed JSON body. Raises BinanceClientError subclasses
        on permanent failures (418, 4xx non-429, malformed body, etc.).
        """
        url = self._base_url + path
        if params:
            query = "&".join(
                f"{k}={v}" for k, v in params.items()
            )
            url = f"{url}?{query}"

        backoff = self._initial_backoff
        last_error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "vexora-ingestion/1.0"},
                )
                with urllib.request.urlopen(
                    req, timeout=self._timeout
                ) as resp:
                    body = resp.read()
                    status = resp.status

                if status == 429:
                    # Rate limit: back off and retry.
                    last_error = BinanceRateLimitError(
                        f"HTTP 429 from Binance (attempt {attempt + 1})"
                    )
                    time.sleep(min(backoff, self._max_backoff))
                    backoff = min(backoff * 2, self._max_backoff)
                    continue

                return self._parse_body(body)

            except BinanceRateLimitError:
                raise
            except BinanceIPBanError:
                raise
            except urllib.error.HTTPError as exc:
                # Permanent client errors (4xx except 429) → no retry.
                if exc.code == 418:
                    raise BinanceIPBanError(
                        f"HTTP 418 from Binance: IP ban (attempt {attempt + 1})"
                    ) from exc
                if 400 <= exc.code < 500 and exc.code != 429:
                    body_text = exc.read().decode("utf-8", errors="replace")
                    raise BinanceClientError(
                        f"HTTP {exc.code} from Binance {path}: {body_text}"
                    ) from exc
                # 5xx or other → retry with backoff.
                last_error = BinanceClientError(
                    f"HTTP {exc.code} from Binance {path} (attempt {attempt + 1})"
                )
                time.sleep(min(backoff, self._max_backoff))
                backoff = min(backoff * 2, self._max_backoff)
                continue
            except (urllib.error.URLError, OSError) as exc:
                # Network error → retry with backoff.
                last_error = BinanceClientError(
                    f"Network error fetching {path}: {exc} (attempt {attempt + 1})"
                )
                time.sleep(min(backoff, self._max_backoff))
                backoff = min(backoff * 2, self._max_backoff)
                continue

        raise BinanceClientError(
            f"Failed to fetch {path} after {self._max_retries + 1} attempts: "
            f"{last_error}"
        ) from last_error

    @staticmethod
    def _parse_body(body: bytes) -> Any:
        """Parse a JSON response body. Raises BinanceClientError on failure."""
        try:
            return json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            raise BinanceClientError(
                f"Malformed JSON response from Binance: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def server_time(self) -> datetime.datetime:
        """Return Binance server time as a UTC-aware datetime.

        Used to determine whether the latest candle is closed.
        """
        data = self._request(_SERVER_TIME_PATH)
        if not isinstance(data, dict) or "serverTime" not in data:
            raise BinanceClientError(
                f"Unexpected /fapi/v1/time response: {data!r}"
            )
        server_time_ms = data["serverTime"]
        if not isinstance(server_time_ms, (int, float)):
            raise BinanceClientError(
                f"serverTime is not numeric: {server_time_ms!r}"
            )
        return datetime.datetime.fromtimestamp(
            server_time_ms / 1000.0, tz=datetime.timezone.utc
        )

    def exchange_info(self) -> dict[str, Any]:
        """Return the parsed /fapi/v1/exchangeInfo response."""
        data = self._request(_EXCHANGE_INFO_PATH)
        if not isinstance(data, dict) or "symbols" not in data:
            raise BinanceClientError(
                f"Unexpected /fapi/v1/exchangeInfo response: {data!r}"
            )
        return data

    def symbol_info(self, symbol: str) -> dict[str, Any]:
        """Return the symbol info dict for ``symbol`` from exchangeInfo.

        Raises BinanceSymbolError if the symbol is not found or not a
        USD-M perpetual contract.
        """
        info = self.exchange_info()
        for s in info["symbols"]:
            if s.get("symbol") == symbol:
                if s.get("contractType") != "PERPETUAL":
                    raise BinanceSymbolError(
                        f"Symbol {symbol!r} is not a USD-M perpetual contract "
                        f"(contractType={s.get('contractType')!r})"
                    )
                return s
        raise BinanceSymbolError(
            f"Symbol {symbol!r} not found on Binance USD-M Futures."
        )

    def validate_symbol_interval(self, symbol: str, interval: str) -> None:
        """Validate that ``symbol`` and ``interval`` are supported.

        Raises BinanceSymbolError or BinanceIntervalError accordingly.
        """
        minutes = interval_to_minutes(interval)  # raises if unsupported
        self.symbol_info(symbol)  # raises if unknown / not perpetual

    def klines(
        self,
        symbol: str,
        interval: str,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        """Fetch a page of klines from /fapi/v1/klines.

        Each returned item is a dict with normalized fields:
            open_time, open, high, low, close, volume,
            close_time, quote_volume, trade_count

        The ``close_time`` field is the raw Binance inclusive close timestamp
        (openTime + interval_ms - 1). Callers that need the internal exclusive
        close boundary should add one millisecond.

        Parameters
        ----------
        symbol : str
            Binance exchange symbol (e.g. "BTCUSDT").
        interval : str
            Binance interval string (e.g. "1h").
        start_time_ms : int | None
            Inclusive lower bound on candle open time (epoch ms).
        end_time_ms : int | None
            Exclusive upper bound on candle open time (epoch ms).
        limit : int
            Max records per request (max 1000).

        Returns
        -------
        list[dict]
            Parsed kline dicts, ordered by open_time ascending.

        Raises
        ------
        BinanceClientError
            If a kline's closeTime is inconsistent with openTime + interval_ms - 1.
        """
        interval_minutes = interval_to_minutes(interval)  # validates interval
        interval_ms = interval_minutes * 60 * 1000

        params: dict[str, str] = {
            "symbol": symbol,
            "interval": interval,
            "limit": str(min(limit, 1000)),
        }
        if start_time_ms is not None:
            params["startTime"] = str(start_time_ms)
        if end_time_ms is not None:
            params["endTime"] = str(end_time_ms)

        data = self._request(_KLINE_PATH, params)
        if not isinstance(data, list):
            raise BinanceClientError(
                f"Unexpected /fapi/v1/klines response type: {type(data).__name__}"
            )

        klines: list[dict[str, Any]] = []
        for idx, entry in enumerate(data):
            kline = self._parse_kline_entry(entry, idx, interval_ms)
            klines.append(kline)
        return klines

    @staticmethod
    def _parse_kline_entry(
        entry: Any, idx: int, interval_ms: int | None = None
    ) -> dict[str, Any]:
        """Parse a single raw kline array into a validated dict.

        Binance kline array layout:
          [0] open_time
          [1] open
          [2] high
          [3] low
          [4] close
          [5] volume
          [6] close_time  (inclusive: openTime + interval_ms - 1)
          [7] quote_asset_volume
          [8] number_of_trades
          [9] taker_buy_base_asset_volume
          [10] taker_buy_quote_asset_volume
          [11] ignore

        Parameters
        ----------
        entry : Any
            Raw kline array from Binance.
        idx : int
            Index of the kline in the response (for error messages).
        interval_ms : int | None
            If provided, validates that closeTime == openTime + interval_ms - 1.
            Raises BinanceClientError on mismatch.

        Returns
        -------
        dict
            Parsed kline with raw Binance close_time (inclusive).
        """
        if not isinstance(entry, list) or len(entry) < 12:
            raise BinanceClientError(
                f"Malformed kline entry at index {idx}: {entry!r}"
            )

        def _to_float(val: Any, field: str) -> float:
            if isinstance(val, bool):
                raise BinanceClientError(
                    f"Invalid {field} (boolean) at kline index {idx}: {val!r}"
                )
            try:
                f = float(val)
            except (TypeError, ValueError) as exc:
                raise BinanceClientError(
                    f"Invalid {field} at kline index {idx}: {val!r}"
                ) from exc
            if not math.isfinite(f):
                raise BinanceClientError(
                    f"Non-finite {field} at kline index {idx}: {val!r}"
                )
            return f

        def _to_int(val: Any, field: str) -> int:
            if isinstance(val, bool):
                raise BinanceClientError(
                    f"Invalid {field} (boolean) at kline index {idx}: {val!r}"
                )
            try:
                return int(val)
            except (TypeError, ValueError) as exc:
                raise BinanceClientError(
                    f"Invalid {field} at kline index {idx}: {val!r}"
                ) from exc

        open_time = _to_int(entry[0], "open_time")
        close_time = _to_int(entry[6], "close_time")

        if interval_ms is not None:
            expected_close = open_time + interval_ms - 1
            if close_time != expected_close:
                raise BinanceClientError(
                    f"Inconsistent closeTime at kline index {idx}: "
                    f"got {close_time}, expected open_time + interval_ms - 1 = "
                    f"{expected_close}"
                )

        return {
            "open_time": open_time,
            "open": _to_float(entry[1], "open"),
            "high": _to_float(entry[2], "high"),
            "low": _to_float(entry[3], "low"),
            "close": _to_float(entry[4], "close"),
            "volume": _to_float(entry[5], "volume"),
            "close_time": close_time,
            "quote_volume": _to_float(entry[7], "quote_volume"),
            "trade_count": _to_int(entry[8], "trade_count"),
        }


__all__: list[str] = [
    "BinanceRestClient",
    "interval_to_minutes",
    "minutes_to_interval",
    "_SUPPORTED_INTERVALS",
]
