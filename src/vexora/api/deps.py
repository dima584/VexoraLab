"""FastAPI dependencies for the Alpha Research Dashboard.

Provides shared dependencies for the DatasetCatalog and Experiment
Registry so that route handlers don't need to manage lifecycle directly.
"""

from __future__ import annotations

from functools import lru_cache

from vexora.data.catalog import DatasetCatalog
from vexora.quant.backtest.research.registry import ResearchRunRegistry


@lru_cache(maxsize=1)
def get_catalog() -> DatasetCatalog:
    """Get a cached DatasetCatalog instance."""
    return DatasetCatalog()


@lru_cache(maxsize=1)
def get_registry() -> ResearchRunRegistry:
    """Get a cached ResearchRunRegistry instance."""
    return ResearchRunRegistry()


__all__: list[str] = ["get_catalog", "get_registry"]
