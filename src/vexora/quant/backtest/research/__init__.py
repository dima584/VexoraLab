"""Historical research pipeline package.

Phase 1.0 — Task 1.4: Historical Research Pipeline.

Public API
----------
Loader: DatasetLoader, load_dataset
Strategy: Strategy, SMACrossoverStrategy
Runner: ResearchResult, run_historical_backtest
Report: build_research_report, export_report, export_research_result,
        export_backtest_result
Errors: ResearchError, DatasetNotFoundError, InvalidRangeError,
        InsufficientDataError
"""

from __future__ import annotations

from .errors import (
    DatasetNotFoundError,
    InsufficientDataError,
    InvalidRangeError,
    ResearchError,
)
from .loader import AmbiguousDatasetError, DatasetLoader, load_dataset
from .report import (
    build_research_report,
    export_backtest_result,
    export_report,
    export_research_result,
)
from .runner import ResearchResult, run_historical_backtest
from .strategy import SMACrossoverStrategy, Strategy

__all__: list[str] = [
    "DatasetLoader",
    "load_dataset",
    "AmbiguousDatasetError",
    "Strategy",
    "SMACrossoverStrategy",
    "ResearchResult",
    "run_historical_backtest",
    "build_research_report",
    "export_report",
    "export_research_result",
    "export_backtest_result",
    "ResearchError",
    "DatasetNotFoundError",
    "InvalidRangeError",
    "InsufficientDataError",
]
