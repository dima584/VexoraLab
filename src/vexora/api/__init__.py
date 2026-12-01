"""Vexora Lab — Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Provides a FastAPI backend for the local research dashboard, connecting
to the existing Research Engine, DatasetCatalog, Experiment Registry,
and BacktestEngine without rewriting any existing functionality.
"""

from __future__ import annotations

from .main import app

__all__: list[str] = ["app"]
