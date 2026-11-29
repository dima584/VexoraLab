"""Unit tests for vexora.data.funding.client — Binance funding rate REST client.

All tests use mocked HTTP responses; no dependence on Binance reachability.
"""

from __future__ import annotations

import datetime
import json
import unittest
from unittest.mock import MagicMock, patch

from vexora.data.funding.client import FundingRateClient, ms_to_utc, utc_to_ms
from vexora.data.funding.errors import (
    FundingClientError,
    FundingIPBanError,
    FundingRateLimitError,
)

_UTC = datetime.timezone.utc


class _MockResponse:
    """Fake urllib response object supporting context-manager protocol."""

    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _make_funding_payload(events: list[dict]) -> bytes:
    return json.dumps(events).encode("utf-8")


def _make_funding_event(
    funding_time_ms: int,
    funding_rate: str = "0.0001",
    mark_price: str = "100000.0",
    exchange_symbol: str = "BTCUSDT",
    rate_type: str | None = "PRECISE",
) -> dict:
    event = {
        "symbol": exchange_symbol,
        "fundingRate": funding_rate,
        "fundingTime": funding_time_ms,
        "markPrice": mark_price,
    }
    if rate_type is not None:
        event["rateType"] = rate_type
    return event


def _start_of_hour_ms(day: int, hour: int) -> int:
    """Epoch ms for 2024-01-15 {hour}:00 UTC."""
    dt = datetime.datetime(2024, 1, 15, hour, 0, 0, tzinfo=_UTC)
    epoch = datetime.datetime(1970, 1, 1, tzinfo=_UTC)
    delta = dt - epoch
    return delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000


def _make_urlopen_mock(responses: dict[str, tuple[bytes, int]]):
    """Return a mock for urllib.request.urlopen keyed by URL substring."""

    def _urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        for key, (body, status) in responses.items():
            if key in url:
                return _MockResponse(body, status)
        raise AssertionError(f"No mock response for URL: {url}")

    return _urlopen


class TestFundingClient(unittest.TestCase):
    """Tests for FundingRateClient with mocked HTTP."""

    def setUp(self) -> None:
        self.client = FundingRateClient(
            timeout_seconds=5.0, max_retries=2, initial_backoff_seconds=0.01
        )

    def test_ms_to_utc_roundtrip(self) -> None:
        dt = datetime.datetime(2024, 1, 15, 10, 0, 0, tzinfo=_UTC)
        ms = utc_to_ms(dt)
        self.assertEqual(ms_to_utc(ms), dt)

    def test_utc_to_ms_roundtrip(self) -> None:
        ms = 1705312800000
        self.assertEqual(utc_to_ms(ms_to_utc(ms)), ms)

    def test_valid_funding_response_parsing(self) -> None:
        t0 = _start_of_hour_ms(0, 0)
        t1 = t0 + 8 * 60 * 60 * 1000  # 8 hours later
        payload = _make_funding_payload([
            _make_funding_event(t0, "0.0001", "100000.0", "BTCUSDT", "PRECISE"),
            _make_funding_event(t1, "-0.0002", "100100.0", "BTCUSDT", "PRECISE"),
        ])

        with patch(
            "urllib.request.urlopen", side_effect=_make_urlopen_mock({
                "/fapi/v1/fundingRate": (payload, 200),
            })
        ):
            events = self.client.funding_rates(
                symbol="BTCUSDT", start_time_ms=t0, end_time_ms=t1, limit=1000
            )

        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["exchange_symbol"], "BTCUSDT")
        self.assertEqual(events[0]["funding_rate"], 0.0001)
        self.assertEqual(events[0]["mark_price"], 100000.0)
        self.assertEqual(events[0]["rate_type"], "PRECISE")
        self.assertEqual(events[0]["funding_time_ms"], t0)
        self.assertEqual(events[1]["funding_rate"], -0.0002)
        self.assertEqual(events[1]["mark_price"], 100100.0)

    def test_funding_rate_without_rate_type(self) -> None:
        t0 = _start_of_hour_ms(0, 0)
        payload = _make_funding_payload([
            _make_funding_event(t0, "0.0001", "100000.0", "BTCUSDT", None),
        ])

        with patch(
            "urllib.request.urlopen", side_effect=_make_urlopen_mock({
                "/fapi/v1/fundingRate": (payload, 200),
            })
        ):
            events = self.client.funding_rates(symbol="BTCUSDT", limit=1000)

        self.assertEqual(len(events), 1)
        self.assertIsNone(events[0]["rate_type"])

    def test_malformed_funding_entry(self) -> None:
        """A funding entry that is not a dict is rejected."""
        bad_payload = json.dumps(["not_a_dict"]).encode("utf-8")
        with patch(
            "urllib.request.urlopen", side_effect=_make_urlopen_mock({
                "/fapi/v1/fundingRate": (bad_payload, 200),
            })
        ):
            with self.assertRaises(FundingClientError):
                self.client.funding_rates(symbol="BTCUSDT", limit=1000)

    def test_invalid_mark_price(self) -> None:
        """A non-positive markPrice is rejected."""
        t0 = _start_of_hour_ms(0, 0)
        payload = _make_funding_payload([
            _make_funding_event(t0, "0.0001", "0.0", "BTCUSDT", "PRECISE"),
        ])

        with patch(
            "urllib.request.urlopen", side_effect=_make_urlopen_mock({
                "/fapi/v1/fundingRate": (payload, 200),
            })
        ):
            with self.assertRaises(FundingClientError):
                self.client.funding_rates(symbol="BTCUSDT", limit=1000)

    def test_non_list_response(self) -> None:
        """A non-list funding rate response is rejected."""
        with patch(
            "urllib.request.urlopen", side_effect=_make_urlopen_mock({
                "/fapi/v1/fundingRate": (b'{"error": "bad"}', 200),
            })
        ):
            with self.assertRaises(FundingClientError):
                self.client.funding_rates(symbol="BTCUSDT", limit=1000)

    def test_http_429_retry(self) -> None:
        """HTTP 429 triggers bounded retries with backoff."""
        import urllib.error

        calls = {"n": 0}

        def _urlopen(req, timeout=None):
            calls["n"] += 1
            if calls["n"] <= self.client._max_retries:
                resp = MagicMock()
                resp.code = 429
                resp.read.return_value = b'{"msg": "Too many requests"}'
                err = urllib.error.HTTPError(
                    "http://x", 429, "Too Many Requests", {}, resp
                )
                raise err
            return _MockResponse(b"[]", 200)

        with patch("urllib.request.urlopen", side_effect=_urlopen):
            result = self.client.funding_rates(_BINANCE_SYMBOL := "BTCUSDT", limit=1000)
        self.assertEqual(result, [])
        self.assertEqual(calls["n"], self.client._max_retries + 1)

    def test_http_418_no_retry(self) -> None:
        """HTTP 418 (IP ban) is raised immediately, not retried."""
        import urllib.error
        resp = MagicMock()
        resp.code = 418
        resp.read.return_value = b'{"msg": "IP banned"}'
        err = urllib.error.HTTPError("http://x", 418, "IP Ban", {}, resp)

        with patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(FundingIPBanError):
                self.client.funding_rates("BTCUSDT", limit=1000)

    def test_server_time(self) -> None:
        """server_time returns a UTC-aware datetime."""
        st = int(datetime.datetime(2024, 1, 15, 12, 0, 0, tzinfo=_UTC).timestamp() * 1000)
        with patch(
            "urllib.request.urlopen", side_effect=_make_urlopen_mock({
                "/fapi/v1/time": (json.dumps({"serverTime": st}).encode("utf-8"), 200),
            })
        ):
            t = self.client.server_time()
        self.assertEqual(t, datetime.datetime(2024, 1, 15, 12, 0, 0, tzinfo=_UTC))
        self.assertIsNotNone(t.tzinfo)


if __name__ == "__main__":
    unittest.main()
