"""Historical research pipeline package.

Phase 1.0 — Task 1.4: Historical Research Pipeline.
(Extended in Task 1.9: Walk-Forward Validation Engine.)

Public API
----------
Loader: DatasetLoader, load_dataset
Strategy: Strategy, SMACrossoverStrategy
Runner: ResearchResult, run_historical_backtest
WalkForward: WalkForwardConfig, WalkForwardResult, WalkForwardEngine,
            run_walk_forward, FoldDefinition, FoldResult
Report: build_research_report, export_report, export_research_result,
        export_backtest_result
Errors: ResearchError, DatasetNotFoundError, InvalidRangeError,
        InsufficientDataError, WalkForwardError, InsufficientFoldDataError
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
from .walkforward import (
    FoldDefinition,
    FoldResult,
    InsufficientFoldDataError,
    WalkForwardConfig,
    WalkForwardEngine,
    WalkForwardError,
    WalkForwardResult,
    run_walk_forward,
)

__all__: list[str] = [
    "DatasetLoader",
    "load_dataset",
    "AmbiguousDatasetError",
    "Strategy",
    "SMACrossoverStrategy",
    "ResearchResult",
    "run_historical_backtest",
    "WalkForwardConfig",
    "WalkForwardResult",
    "WalkForwardEngine",
    "WalkForwardError",
    "InsufficientFoldDataError",
    "FoldDefinition",
    "FoldResult",
    "run_walk_forward",
    "build_research_report",
    "export_report",
    "export_research_result",
    "export_backtest_result",
    "ResearchError",
    "DatasetNotFoundError",
    "InvalidRangeError",
    "InsufficientDataError",
]
