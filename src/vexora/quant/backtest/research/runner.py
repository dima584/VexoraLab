"""Research runner: end-to-end historical backtest orchestration.

Phase 1.0 — Task 1.4: Historical Research Pipeline.

Orchestrates:

    DatasetCatalog → Historical OHLCV → Strategy → BacktestEngine →
    Performance Analytics → JSON Report.

The runner does not duplicate execution or analytics logic; it composes the
existing loader, strategy, engine, and analytics modules.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Sequence

from vexora.data.catalog import DatasetCatalog

from ..analytics import (
    PerformanceMetrics,
    build_backtest_report,
    calculate_performance,
)
from ..costs import DEFAULT_PORTFOLIO_CONFIG, PortfolioConfig, TradingCostConfig, ZERO_COST_CONFIG
from ..engine import BacktestEngine
from ..models import BacktestResult, TradeSignal
from .errors import DatasetNotFoundError, InsufficientDataError, ResearchError
from .loader import AmbiguousDatasetError, DatasetLoader
from .strategy import Strategy


@dataclass(frozen=True)
class ResearchResult:
    """Structured result of a historical research backtest run."""

    dataset_id: str | None
    symbol: str
    tf_minutes: int
    strategy_name: str
    strategy_parameters: dict
    signals: tuple[TradeSignal, ...]
    backtest_result: BacktestResult
    performance_metrics: PerformanceMetrics
    report: dict
    cost_config: dict
    portfolio_config: dict


def run_historical_backtest(
    *,
    symbol: str,
    tf_minutes: int,
    strategy: Strategy,
    start_utc: datetime.datetime | None = None,
    end_utc: datetime.datetime | None = None,
    cost_config: TradingCostConfig | None = None,
    portfolio_config: PortfolioConfig | None = None,
    catalog: DatasetCatalog | None = None,
    dataset_id: str | None = None,
) -> ResearchResult:
    """Run a complete historical backtest research workflow.

    Steps
    -----
    1. Load the requested dataset through the DatasetCatalog.
    2. Validate symbol, timeframe and date range.
    3. Generate signals using the selected strategy.
    4. Run the BacktestEngine with the supplied cost/portfolio config.
    5. Calculate PerformanceMetrics.
    6. Build the JSON report.
    7. Return a structured research result.

    Parameters
    ----------
    symbol : str
        Canonical Vexora symbol.
    tf_minutes : int
        Timeframe in minutes.
    strategy : Strategy
        Signal-generating strategy.
    start_utc, end_utc : datetime.datetime | None
        Optional inclusive/exclusive UTC bounds on candle open time.
    cost_config : TradingCostConfig | None
        Trading cost assumptions. Defaults to zero cost.
    portfolio_config : PortfolioConfig | None
        Portfolio / margin configuration. Defaults to the default config.
    catalog : DatasetCatalog | None
        Catalog instance. Defaults to a new catalog at the standard path.
    dataset_id : str | None
        Exact dataset version to load. If omitted and multiple datasets
        match the symbol/timeframe, an AmbiguousDatasetError is raised.

    Returns
    -------
    ResearchResult
        Dataset identity, signals, backtest result, analytics and report.

    Raises
    ------
    DatasetNotFoundError
        If no dataset is registered for the symbol/timeframe.
    AmbiguousDatasetError
        If multiple datasets match and no dataset_id is given.
    InsufficientDataError
        If the dataset is empty or too short for the strategy.
    """
    if not isinstance(strategy, Strategy):
        # Structural typing: check for the required method instead of
        # isinstance so any Protocol-conforming object works.
        if not hasattr(strategy, "generate_signals"):
            raise TypeError("strategy must provide generate_signals(candles)")

    cost_config = cost_config or ZERO_COST_CONFIG
    portfolio_config = portfolio_config or DEFAULT_PORTFOLIO_CONFIG

    # --- 1 & 2. Load and validate the dataset ---
    loader = DatasetLoader(catalog=catalog)
    try:
        candles = loader.load(
            symbol=symbol,
            tf_minutes=tf_minutes,
            start_utc=start_utc,
            end_utc=end_utc,
            dataset_id=dataset_id,
        )
    finally:
        loader.close()

    if not candles:
        raise InsufficientDataError(
            f"No candles available for symbol={symbol!r} tf_minutes={tf_minutes} "
            f"in the requested range."
        )

    # Report the exact selected dataset_id.
    selected_dataset_id = loader.find_dataset_id(symbol, tf_minutes)
    if dataset_id is not None:
        selected_dataset_id = dataset_id

    # --- 3. Generate signals ---
    signals = tuple(strategy.generate_signals(candles))

    # --- 4. Run the execution engine ---
    engine = BacktestEngine(
        symbol,
        candles,
        cost_config=cost_config,
        portfolio_config=portfolio_config,
    )
    for signal in signals:
        engine.submit_signal(signal)
    backtest_result = engine.run()

    # --- 5. Calculate performance analytics ---
    performance_metrics = calculate_performance(
        backtest_result, timeframe_minutes=tf_minutes
    )

    # --- 6. Build the JSON report ---
    report = build_backtest_report(backtest_result, timeframe_minutes=tf_minutes)

    return ResearchResult(
        dataset_id=selected_dataset_id,
        symbol=symbol,
        tf_minutes=tf_minutes,
        strategy_name=strategy.name,
        strategy_parameters=dict(strategy.parameters),
        signals=signals,
        backtest_result=backtest_result,
        performance_metrics=performance_metrics,
        report=report,
        cost_config={
            "taker_fee_rate": cost_config.taker_fee_rate,
            "slippage_rate": cost_config.slippage_rate,
        },
        portfolio_config={
            "initial_balance": portfolio_config.initial_balance,
            "leverage": portfolio_config.leverage,
            "max_margin_utilization": portfolio_config.max_margin_utilization,
        },
    )


__all__: list[str] = [
    "ResearchResult",
    "run_historical_backtest",
]
