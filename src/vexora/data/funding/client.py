"""Binance USD-M Futures funding rate public REST client.

Phase 1.0 — Task 1.8: Funding Rate Data & Backtest Accounting.

Uses only the Python standard library (``urllib.request``). No API keys,
no private endpoints, no trading operations.

Endpoint used
-------------
- GET /fapi/v1/fundingRate — funding rate history

Parameters
----------
- symbol: required (e.g. "BTCUSDT")
- startTime: inclusive, epoch ms
- endTime: inclusive, epoch ms
- limit: maximum 1000 (default 100)

Responses are ordered ascending by fundingTime and contain:
- symbol
- fundingRate (string)
- fundingTime (epoch ms)
- markPrice (string)
- rateType (optional, e.g. "PRECISE", "ESTIMATED")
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
    FundingClientError,
    FundingIPBanError,
    FundingRateLimitError,
    FundingSymbolError,
)

_BASE_URL = "https://fapi.binance.com"
_FUNDING_RATE_PATH = "/fapi/v1/fundingRate"
_SERVER_TIME_PATH = "/fapi/v1/time"

_DEFAULT_TIMEOUT = 30.0
_MAX_RETRIES = 5
_INITIAL_BACKOFF_SECONDS = 1.0
_MAX_BACKOFF_SECONDS = 60.0


def ms_to_utc(ms: int) -> datetime.datetime:
    """Convert epoch milliseconds to a UTC-aware datetime.

    Uses integer arithmetic to avoid floating-point precision loss.
    """
    seconds, millis = divmod(ms, 1000)
    return datetime.datetime.fromtimestamp(seconds, tz=datetime.timezone.utc) + datetime.timedelta(
        milliseconds=millis
    )


def utc_to_ms(dt: datetime.datetime) -> int:
    """Convert a UTC-aware datetime to epoch milliseconds."""
    epoch = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
    delta = dt - epoch
    return delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000


class FundingRateClient:
    """Client for Binance USD-M Futures funding rate history.

    Parameters
    ----------
    base_url : str
        Base URL for the Binance API.
    timeout_seconds : float
        Per-request connection/read timeout.
    max_retries : int
        Maximum retries for transient errors and HTTP 429.
    initial_backoff_seconds : float
        Initial exponential backoff delay.
    max_backoff_seconds : float
        Cap on exponential backoff delay.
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

        Returns the parsed JSON body. Raises FundingClientError subclasses
        on permanent failures.
        """
        url = self._base_url + path
        if params:
            query = "&".join(f"{k}={v}" for k, v in params.items())
            url = f"{url}?{query}"

        backoff = self._initial_backoff
        last_error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "vexora-funding/1.0"},
                )
                with urllib.request.urlopen(
                    req, timeout=self._timeout
                ) as resp:
                    body = resp.read()
                    status = resp.status

                if status == 429:
                    last_error = FundingRateLimitError(
                        f"HTTP 429 from Binance (attempt {attempt + 1})"
                    )
                    time.sleep(min(backoff, self._max_backoff))
                    backoff = min(backoff * 2, self._max_backoff)
                    continue

                return self._parse_body(body)

            except FundingRateLimitError:
                raise
            except FundingIPBanError:
                raise
            except urllib.error.HTTPError as exc:
                if exc.code == 418:
                    raise FundingIPBanError(
                        f"HTTP 418 from Binance: IP ban (attempt {attempt + 1})"
                    ) from exc
                if 400 <= exc.code < 500 and exc.code != 429:
                    body_text = exc.read().decode("utf-8", errors="replace")
                    raise FundingClientError(
                        f"HTTP {exc.code} from Binance {path}: {body_text}"
                    ) from exc
                last_error = FundingClientError(
                    f"HTTP {exc.code} from Binance {path} (attempt {attempt + 1})"
                )
                time.sleep(min(backoff, self._max_backoff))
                backoff = min(backoff * 2, self._max_backoff)
                continue
            except (urllib.error.URLError, OSError) as exc:
                last_error = FundingClientError(
                    f"Network error fetching {path}: {exc} (attempt {attempt + 1})"
                )
                time.sleep(min(backoff, self._max_backoff))
                backoff = min(backoff * 2, self._max_backoff)
                continue

        raise FundingClientError(
            f"Failed to fetch {path} after {self._max_retries + 1} attempts: "
            f"{last_error}"
        ) from last_error

    @staticmethod
    def _parse_body(body: bytes) -> Any:
        """Parse a JSON response body."""
        try:
            return json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            raise FundingClientError(
                f"Malformed JSON response from Binance: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def server_time(self) -> datetime.datetime:
        """Return Binance server time as a UTC-aware datetime."""
        data = self._request(_SERVER_TIME_PATH)
        if not isinstance(data, dict) or "serverTime" not in data:
            raise FundingClientError(
                f"Unexpected /fapi/v1/time response: {data!r}"
            )
        server_time_ms = data["serverTime"]
        if not isinstance(server_time_ms, (int, float)):
            raise FundingClientError(
                f"serverTime is not numeric: {server_time_ms!r}"
            )
        return ms_to_utc(int(server_time_ms))

    def funding_rates(
        self,
        symbol: str,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        """Fetch a page of funding rate events from /fapi/v1/fundingRate.

        Parameters
        ----------
        symbol : str
            Binance exchange symbol (e.g. "BTCUSDT").
        start_time_ms : int | None
            Inclusive lower bound on fundingTime (epoch ms).
        end_time_ms : int | None
            Inclusive upper bound on fundingTime (epoch ms).
        limit : int
            Max records per request (max 1000).

        Returns
        -------
        list[dict]
            Parsed funding rate dicts, ordered by fundingTime ascending.
            Each dict has: symbol, funding_rate, funding_time_ms,
            mark_price, rate_type (optional).
        """
        params: dict[str, str] = {
            "symbol": symbol,
            "limit": str(min(limit, 1000)),
        }
        if start_time_ms is not None:
            params["startTime"] = str(start_time_ms)
        if end_time_ms is not None:
            params["endTime"] = str(end_time_ms)

        data = self._request(_FUNDING_RATE_PATH, params)
        if not isinstance(data, list):
            raise FundingClientError(
                f"Unexpected /fapi/v1/fundingRate response type: {type(data).__name__}"
            )

        events: list[dict[str, Any]] = []
        for idx, entry in enumerate(data):
            event = self._parse_funding_entry(entry, idx)
            events.append(event)
        return events

    @staticmethod
    def _parse_funding_entry(entry: Any, idx: int) -> dict[str, Any]:
        """Parse a single funding rate entry into a validated dict.

        Binance fundingRate array entry layout (object):
          symbol: string
          fundingRate: string (numeric)
          fundingTime: number (epoch ms)
          markPrice: string (numeric)
          rateType: string | null (optional)
        """
        if not isinstance(entry, dict):
            raise FundingClientError(
                f"Malformed funding rate entry at index {idx}: expected object, "
                f"got {type(entry).__name__}: {entry!r}"
            )

        def _to_float(val: Any, field: str) -> float:
            if isinstance(val, bool):
                raise FundingClientError(
                    f"Invalid {field} (boolean) at funding entry {idx}: {val!r}"
                )
            try:
                f = float(val)
            except (TypeError, ValueError) as exc:
                raise FundingClientError(
                    f"Invalid {field} at funding entry {idx}: {val!r}"
                ) from exc
            if not math.isfinite(f):
                raise FundingClientError(
                    f"Non-finite {field} at funding entry {idx}: {val!r}"
                )
            return f

        def _to_int(val: Any, field: str) -> int:
            if isinstance(val, bool):
                raise FundingClientError(
                    f"Invalid {field} (boolean) at funding entry {idx}: {val!r}"
                )
            try:
                return int(val)
            except (TypeError, ValueError) as exc:
                raise FundingClientError(
                    f"Invalid {field} at funding entry {idx}: {val!r}"
                ) from exc

        exchange_symbol = entry.get("symbol")
        if not isinstance(exchange_symbol, str) or not exchange_symbol:
            raise FundingClientError(
                f"Invalid symbol at funding entry {idx}: {exchange_symbol!r}"
            )

        funding_rate = _to_float(entry.get("fundingRate"), "fundingRate")
        funding_time_ms = _to_int(entry.get("fundingTime"), "fundingTime")
        mark_price = _to_float(entry.get("markPrice"), "markPrice")
        rate_type = entry.get("rateType")
        if rate_type is not None and not isinstance(rate_type, str):
            rate_type = str(rate_type)

        if mark_price <= 0:
            raise FundingClientError(
                f"markPrice must be positive at funding entry {idx}: {mark_price!r}"
            )

        return {
            "exchange_symbol": exchange_symbol,
            "funding_rate": funding_rate,
            "funding_time_ms": funding_time_ms,
            "mark_price": mark_price,
            "rate_type": rate_type,
        }


__all__: list[str] = [
    "FundingRateClient",
    "ms_to_utc",
    "utc_to_ms",
    "_FUNDING_RATE_PATH",
]
