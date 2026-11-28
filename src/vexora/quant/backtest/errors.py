"""Typed exceptions for the backtesting execution core.

Phase 1.0 — Task 1.1: Execution Core.
"""

from __future__ import annotations


class BacktestError(Exception):
    """Base exception for all backtesting engine errors."""


class SignalError(BacktestError):
    """Raised when a signal cannot be accepted by the engine (e.g. wrong
    symbol or overlap with an active position)."""


class DataIntegrityError(BacktestError):
    """Raised when input candle data violates integrity constraints
    (non-chronological, duplicate, empty, wrong symbol, ...)."""
