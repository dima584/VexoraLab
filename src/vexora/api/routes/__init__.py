"""Route modules for the Alpha Research Dashboard API."""

from __future__ import annotations

from .health import router as health_router
from .overview import router as overview_router
from .datasets import router as datasets_router
from .runs import router as runs_router
from .backtest import router as backtest_router
from .compare import router as compare_router

__all__: list[str] = [
    "health_router",
    "overview_router",
    "datasets_router",
    "runs_router",
    "backtest_router",
    "compare_router",
]
