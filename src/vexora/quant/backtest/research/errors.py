"""Typed exceptions for the historical research pipeline.

Phase 1.0 — Task 1.4: Historical Research Pipeline.
"""

from __future__ import annotations


class ResearchError(Exception):
    """Base exception for all research pipeline errors."""


class DatasetNotFoundError(ResearchError):
    """Raised when no registered dataset matches the requested symbol/timeframe."""


class InvalidRangeError(ResearchError):
    """Raised when the requested start/end UTC range is invalid."""


class InsufficientDataError(ResearchError):
    """Raised when the dataset has too few candles for the requested operation."""
