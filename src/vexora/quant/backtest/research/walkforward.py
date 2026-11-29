"""Walk-Forward Validation Engine.

Phase 1.0 — Task 1.9: Walk-Forward Validation Engine.

Provides reproducible out-of-sample evaluation of a fixed strategy across
sequential rolling windows. Each fold uses an independent portfolio and
reuses the existing BacktestEngine, Trading Costs, Funding, and Analytics
components without modifying their semantics.

This is *not* an ML training or hyperparameter optimization process. It is
a rolling out-of-sample evaluation of a fixed strategy.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from statistics import fmean, median
from typing import Sequence

from vexora.data.catalog import DatasetCatalog
from vexora.data.contracts import OHLCVRow

from ..analytics import (
    PerformanceMetrics,
    build_backtest_report,
    calculate_performance,
)
from ..costs import (
    DEFAULT_PORTFOLIO_CONFIG,
    PortfolioConfig,
    TradingCostConfig,
    ZERO_COST_CONFIG,
)
from ..engine import BacktestEngine
from ..models import BacktestResult, TradeSignal
from .errors import (
    DatasetNotFoundError,
    InsufficientDataError,
    InvalidRangeError,
    ResearchError,
)
from .loader import AmbiguousDatasetError, DatasetLoader
from .registry import ResearchRunRegistry, register_walk_forward_run
from .report import build_research_report, export_report
from .runner import ResearchResult, run_historical_backtest
from .strategy import Strategy

_UTC = datetime.timezone.utc


class WalkForwardError(ResearchError):
    """Base exception for walk-forward validation errors."""


class InsufficientFoldDataError(WalkForwardError):
    """Raised when there isn't enough data for a walk-forward fold."""


@dataclass(frozen=True)
class WalkForwardConfig:
    """Configuration for walk-forward validation.

    All durations are in days and must be positive integers.
    Timestamps are UTC-aware.

    Parameters
    ----------
    dataset_id : str
        Exact registered OHLCV dataset version to use.
    symbol : str
        Canonical Vexora symbol (e.g. "BTC/USDT:USDT").
    tf_minutes : int
        Candle timeframe in minutes.
    lookback_days : int
        Historical context window duration in days. Provides warm-up data
        for indicators (e.g. SMA) before each test window.
    test_days : int
        Out-of-sample test window duration in days.
    step_days : int
        Rolling step duration in days. Moves both context and test windows
        forward by this amount for each fold.
    initial_balance : float
        Starting wallet balance for each fold (independent per fold).
    leverage : float
        Leverage multiplier for portfolio accounting.
    max_margin_utilization : float
        Maximum fraction of equity that may be reserved as initial margin.
    strategy : Strategy
        Fixed strategy instance used for all folds. Parameters are fixed
        throughout the walk-forward (no optimization).
    cost_config : TradingCostConfig | None
        Trading cost assumptions. Defaults to research assumptions
        (fee=0.0004, slippage=0.0005).
    portfolio_config : PortfolioConfig | None
        Portfolio / margin configuration. Defaults to initial_balance,
        leverage=1, max_margin_utilization=0.60.
    funding_dataset_id : str | None
        Exact registered funding dataset version for settlement accounting.
        If omitted, no funding is applied.
    """

    dataset_id: str
    symbol: str
    tf_minutes: int
    lookback_days: int
    test_days: int
    step_days: int
    initial_balance: float = 1000.0
    leverage: float = 1.0
    max_margin_utilization: float = 0.60
    strategy: Strategy | None = None
    cost_config: TradingCostConfig | None = None
    portfolio_config: PortfolioConfig | None = None
    funding_dataset_id: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("lookback_days", self.lookback_days),
            ("test_days", self.test_days),
            ("step_days", self.step_days),
        ):
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"{name} must be a positive integer")
            if value <= 0:
                raise ValueError(f"{name} must be positive")
        if self.initial_balance <= 0:
            raise ValueError("initial_balance must be positive")
        if self.leverage <= 0:
            raise ValueError("leverage must be positive")
        if not 0 < self.max_margin_utilization <= 1:
            raise ValueError("max_margin_utilization must be in (0, 1]")
        if self.strategy is not None and not hasattr(
            self.strategy, "generate_signals"
        ):
            raise TypeError("strategy must provide generate_signals(candles)")
        object.__setattr__(
            self,
            "cost_config",
            self.cost_config
            or TradingCostConfig(taker_fee_rate=0.0004, slippage_rate=0.0005),
        )
        object.__setattr__(
            self,
            "portfolio_config",
            self.portfolio_config
            or PortfolioConfig(
                initial_balance=self.initial_balance,
                leverage=self.leverage,
                max_margin_utilization=self.max_margin_utilization,
            ),
        )


@dataclass(frozen=True)
class FoldDefinition:
    """Definition of a single walk-forward fold."""

    fold_id: str
    context_start_utc: datetime.datetime
    context_end_utc: datetime.datetime
    test_start_utc: datetime.datetime
    test_end_utc: datetime.datetime


@dataclass(frozen=True)
class FoldResult:
    """Result of a single walk-forward fold."""

    fold_id: str
    context_start_utc: datetime.datetime
    context_end_utc: datetime.datetime
    test_start_utc: datetime.datetime
    test_end_utc: datetime.datetime
    candles_count: int
    signals_generated: int
    accepted_signals: int
    rejected_signals: int
    unfilled_signals: int
    closed_trades: int
    open_position: bool
    initial_balance: float
    final_equity: float
    net_pnl: float
    return_pct: float | None
    total_fees: float
    total_funding_pnl: float
    max_drawdown_absolute: float
    max_drawdown_pct: float | None
    sharpe_ratio: float | None
    sortino_ratio: float | None
    profit_factor: float | None
    win_rate: float | None
    execution_diagnostics: dict


@dataclass(frozen=True)
class WalkForwardResult:
    """Structured result of a walk-forward validation run."""

    config: WalkForwardConfig
    folds: tuple[FoldResult, ...]
    num_folds: int
    profitable_folds: int
    losing_folds: int
    average_fold_return: float | None
    median_fold_return: float | None
    best_fold: FoldResult | None
    worst_fold: FoldResult | None
    sum_fold_net_pnl: float
    average_drawdown: float
    average_closed_trades_per_fold: float
    timing_policy: str
    report: dict


def _generate_folds(
    *,
    data_start_utc: datetime.datetime,
    data_end_utc: datetime.datetime,
    lookback_days: int,
    test_days: int,
    step_days: int,
) -> tuple[FoldDefinition, ...]:
    """Generate sequential rolling fold definitions.

    For each fold i:
        test_start_i = data_start + lookback_days + i * step_days
        test_end_i   = test_start_i + test_days
        context_i    = [data_start + i * step_days, test_start_i)

    Folds are generated only when the complete test window fits within
    [data_start, data_end). Test windows never overlap.

    Parameters
    ----------
    data_start_utc : datetime.datetime
        Inclusive start of the available data range.
    data_end_utc : datetime.datetime
        Exclusive end of the available data range.
    lookback_days : int
        Historical context window in days.
    test_days : int
        Out-of-sample test window in days.
    step_days : int
        Rolling step duration in days.

    Returns
    -------
    tuple[FoldDefinition, ...]
        Fold definitions in chronological order.
    """
    lookback_delta = datetime.timedelta(days=lookback_days)
    test_delta = datetime.timedelta(days=test_days)
    step_delta = datetime.timedelta(days=step_days)

    folds: list[FoldDefinition] = []
    i = 0
    while True:
        test_start = data_start_utc + lookback_delta + i * step_delta
        test_end = test_start + test_delta
        context_start = data_start_utc + i * step_delta
        context_end = test_start

        if test_end > data_end_utc:
            break

        folds.append(
            FoldDefinition(
                fold_id=f"fold_{i:03d}",
                context_start_utc=context_start,
                context_end_utc=context_end,
                test_start_utc=test_start,
                test_end_utc=test_end,
            )
        )
        i += 1

    return tuple(folds)


def _filter_signals_in_window(
    signals: Sequence[TradeSignal],
    start_utc: datetime.datetime,
    end_utc: datetime.datetime,
) -> tuple[TradeSignal, ...]:
    """Return signals whose timestamp is in [start_utc, end_utc)."""
    return tuple(
        s for s in signals if start_utc <= s.timestamp_utc < end_utc
    )


def _filter_funding_events_in_window(
    funding_events: list[dict],
    start_utc: datetime.datetime,
    end_utc: datetime.datetime,
) -> list[dict]:
    """Return funding events whose timestamp is in [start_utc, end_utc)."""
    return [
        ev
        for ev in funding_events
        if start_utc <= ev["funding_time_utc"] < end_utc
    ]


def _fold_result_from_backtest(
    *,
    fold_def: FoldDefinition,
    candles: Sequence[OHLCVRow],
    strategy: Strategy,
    all_signals: tuple[TradeSignal, ...],
    oos_signals: tuple[TradeSignal, ...],
    backtest_result: BacktestResult,
    metrics: PerformanceMetrics,
    report: dict,
    cost_config: TradingCostConfig,
    portfolio_config: PortfolioConfig,
) -> FoldResult:
    """Build a FoldResult from a backtest run."""
    return FoldResult(
        fold_id=fold_def.fold_id,
        context_start_utc=fold_def.context_start_utc,
        context_end_utc=fold_def.context_end_utc,
        test_start_utc=fold_def.test_start_utc,
        test_end_utc=fold_def.test_end_utc,
        candles_count=len(candles),
        signals_generated=len(all_signals),
        accepted_signals=len(oos_signals),
        rejected_signals=len(backtest_result.rejected_signals),
        unfilled_signals=len(backtest_result.unfilled_signals),
        closed_trades=backtest_result.trade_count,
        open_position=backtest_result.open_position is not None,
        initial_balance=portfolio_config.initial_balance,
        final_equity=backtest_result.final_equity,
        net_pnl=metrics.total_net_pnl,
        return_pct=metrics.total_return_pct,
        total_fees=backtest_result.total_fees,
        total_funding_pnl=backtest_result.total_funding_pnl,
        max_drawdown_absolute=metrics.max_drawdown_absolute,
        max_drawdown_pct=metrics.max_drawdown_pct,
        sharpe_ratio=metrics.sharpe_ratio,
        sortino_ratio=metrics.sortino_ratio,
        profit_factor=metrics.profit_factor,
        win_rate=metrics.win_rate,
        execution_diagnostics=report.get("execution_diagnostics", {}),
    )


class WalkForwardEngine:
    """Walk-forward validation engine.

    Executes a fixed strategy across sequential out-of-sample windows using
    the existing BacktestEngine, Trading Costs, Funding, and Analytics
    components. Each fold starts with an independent portfolio.

    Does not modify BacktestEngine or Analytics semantics.
    """

    def __init__(
        self,
        *,
        config: WalkForwardConfig,
        catalog: DatasetCatalog | None = None,
    ) -> None:
        self._config = config
        self._catalog = catalog or DatasetCatalog()
        self._owns_catalog = catalog is None

    def _load_all_candles(
        self,
    ) -> tuple[OHLCVRow, ...]:
        """Load all candles for the configured dataset and symbol."""
        loader = DatasetLoader(catalog=self._catalog)
        try:
            candles = loader.load(
                symbol=self._config.symbol,
                tf_minutes=self._config.tf_minutes,
                dataset_id=self._config.dataset_id,
            )
        finally:
            loader.close()
        if not candles:
            raise InsufficientDataError(
                f"No candles available for symbol={self._config.symbol!r} "
                f"tf_minutes={self._config.tf_minutes} "
                f"with dataset_id={self._config.dataset_id!r}."
            )
        return tuple(candles)

    def _load_funding_events(
        self,
        start_utc: datetime.datetime,
        end_utc: datetime.datetime,
    ) -> list[dict]:
        """Load funding events for the configured funding dataset."""
        if self._config.funding_dataset_id is None:
            return []
        rows = self._catalog.query_funding(
            symbol=self._config.symbol,
            dataset_id=self._config.funding_dataset_id,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        return [
            {
                "funding_time_utc": row["funding_time_utc"],
                "funding_rate": row["funding_rate"],
                "mark_price": row["mark_price"],
            }
            for row in rows
        ]

    def run(self) -> WalkForwardResult:
        """Execute the walk-forward validation.

        Generates folds, runs a backtest per fold, and computes aggregate
        statistics.

        Returns
        -------
        WalkForwardResult
            Structured walk-forward result with per-fold and aggregate data.
        """
        config = self._config
        strategy = config.strategy
        if strategy is None:
            raise WalkForwardError(
                "WalkForwardConfig.strategy must be set before running"
            )

        # Load all candles once for the dataset
        all_candles = self._load_all_candles()
        if not all_candles:
            raise InsufficientDataError(
                f"No candles available for symbol={config.symbol!r} "
                f"tf_minutes={config.tf_minutes} "
                f"with dataset_id={config.dataset_id!r}."
            )

        data_start_utc = all_candles[0].open_utc
        data_end_utc = all_candles[-1].close_utc

        # Generate fold definitions
        folds = _generate_folds(
            data_start_utc=data_start_utc,
            data_end_utc=data_end_utc,
            lookback_days=config.lookback_days,
            test_days=config.test_days,
            step_days=config.step_days,
        )

        if not folds:
            raise InsufficientFoldDataError(
                "Insufficient data for any walk-forward fold. "
                "Ensure the dataset covers at least lookback_days + test_days."
            )

        # Load all funding events once for the full range
        all_funding_events = self._load_funding_events(data_start_utc, data_end_utc)

        fold_results: list[FoldResult] = []

        for fold_def in folds:
            # Select candles for this fold: [context_start, test_end)
            fold_candles = tuple(
                c
                for c in all_candles
                if fold_def.context_start_utc <= c.open_utc < fold_def.test_end_utc
            )
            if not fold_candles:
                continue

            # Generate signals on all fold candles (for indicator warm-up)
            all_signals = tuple(strategy.generate_signals(fold_candles))

            # Filter signals to OOS window only
            oos_signals = _filter_signals_in_window(
                all_signals, fold_def.test_start_utc, fold_def.test_end_utc
            )

            # Filter funding events to fold range
            fold_funding = _filter_funding_events_in_window(
                all_funding_events,
                fold_def.context_start_utc,
                fold_def.test_end_utc,
            )

            # Run backtest on fold candles with OOS signals
            engine = BacktestEngine(
                config.symbol,
                fold_candles,
                cost_config=config.cost_config,
                portfolio_config=config.portfolio_config,
                funding_events=fold_funding,
            )
            for signal in oos_signals:
                engine.submit_signal(signal)
            backtest_result = engine.run()

            # Calculate performance metrics
            metrics = calculate_performance(
                backtest_result, timeframe_minutes=config.tf_minutes
            )

            # Build backtest report
            report = build_backtest_report(
                backtest_result, timeframe_minutes=config.tf_minutes
            )

            # Build fold result
            fold_result = _fold_result_from_backtest(
                fold_def=fold_def,
                candles=fold_candles,
                strategy=strategy,
                all_signals=all_signals,
                oos_signals=oos_signals,
                backtest_result=backtest_result,
                metrics=metrics,
                report=report,
                cost_config=config.cost_config,
                portfolio_config=config.portfolio_config,
            )
            fold_results.append(fold_result)

        # Compute aggregate statistics
        net_pnls = [f.net_pnl for f in fold_results]
        returns = [f.return_pct for f in fold_results if f.return_pct is not None]
        drawdowns = [f.max_drawdown_absolute for f in fold_results]
        trade_counts = [f.closed_trades for f in fold_results]

        profitable_folds = sum(1 for p in net_pnls if p > 0)
        losing_folds = sum(1 for p in net_pnls if p < 0)

        average_fold_return: float | None = None
        if returns:
            average_fold_return = fmean(returns)

        median_fold_return: float | None = None
        if returns:
            median_fold_return = median(returns)

        best_fold: FoldResult | None = None
        worst_fold: FoldResult | None = None
        if fold_results:
            best_fold = max(fold_results, key=lambda f: f.net_pnl)
            worst_fold = min(fold_results, key=lambda f: f.net_pnl)

        sum_fold_net_pnl = sum(net_pnls, 0.0)
        average_drawdown = fmean(drawdowns) if drawdowns else 0.0
        average_closed_trades_per_fold = (
            fmean(trade_counts) if trade_counts else 0.0
        )

        # Build report
        report = self._build_report(
            folds=fold_results,
            fold_results=fold_results,
            average_fold_return=average_fold_return,
            median_fold_return=median_fold_return,
            best_fold=best_fold,
            worst_fold=worst_fold,
            sum_fold_net_pnl=sum_fold_net_pnl,
            average_drawdown=average_drawdown,
            average_closed_trades_per_fold=average_closed_trades_per_fold,
        )

        return WalkForwardResult(
            config=config,
            folds=tuple(fold_results),
            num_folds=len(fold_results),
            profitable_folds=profitable_folds,
            losing_folds=losing_folds,
            average_fold_return=average_fold_return,
            median_fold_return=median_fold_return,
            best_fold=best_fold,
            worst_fold=worst_fold,
            sum_fold_net_pnl=sum_fold_net_pnl,
            average_drawdown=average_drawdown,
            average_closed_trades_per_fold=average_closed_trades_per_fold,
            timing_policy=BacktestEngine.timing_policy,
            report=report,
        )

    def _build_report(
        self,
        *,
        folds: list[FoldResult],
        fold_results: list[FoldResult],
        average_fold_return: float | None,
        median_fold_return: float | None,
        best_fold: FoldResult | None,
        worst_fold: FoldResult | None,
        sum_fold_net_pnl: float,
        average_drawdown: float,
        average_closed_trades_per_fold: float,
    ) -> dict:
        """Build the walk-forward JSON report dictionary."""
        config = self._config

        folds_report = []
        for f in folds:
            folds_report.append(
                {
                    "fold_id": f.fold_id,
                    "context_start_utc": f.context_start_utc.isoformat(),
                    "context_end_utc": f.context_end_utc.isoformat(),
                    "test_start_utc": f.test_start_utc.isoformat(),
                    "test_end_utc": f.test_end_utc.isoformat(),
                    "candles_count": f.candles_count,
                    "signals_generated": f.signals_generated,
                    "accepted_signals": f.accepted_signals,
                    "rejected_signals": f.rejected_signals,
                    "unfilled_signals": f.unfilled_signals,
                    "closed_trades": f.closed_trades,
                    "open_position": f.open_position,
                    "initial_balance": f.initial_balance,
                    "final_equity": f.final_equity,
                    "net_pnl": f.net_pnl,
                    "return_pct": f.return_pct,
                    "total_fees": f.total_fees,
                    "total_funding_pnl": f.total_funding_pnl,
                    "max_drawdown_absolute": f.max_drawdown_absolute,
                    "max_drawdown_pct": f.max_drawdown_pct,
                    "sharpe_ratio": f.sharpe_ratio,
                    "sortino_ratio": f.sortino_ratio,
                    "profit_factor": f.profit_factor,
                    "win_rate": f.win_rate,
                    "execution_diagnostics": f.execution_diagnostics,
                }
            )

        return {
            "schema_version": "vexora.walkforward.report.v1",
            "ohlcv_dataset_id": config.dataset_id,
            "funding_dataset_id": config.funding_dataset_id,
            "symbol": config.symbol,
            "timeframe_minutes": config.tf_minutes,
            "strategy": {
                "name": config.strategy.name,
                "parameters": config.strategy.parameters,
            },
            "config": {
                "lookback_days": config.lookback_days,
                "test_days": config.test_days,
                "step_days": config.step_days,
                "initial_balance": config.initial_balance,
                "leverage": config.leverage,
                "max_margin_utilization": config.max_margin_utilization,
                "cost_config": {
                    "taker_fee_rate": config.cost_config.taker_fee_rate,
                    "slippage_rate": config.cost_config.slippage_rate,
                },
                "portfolio_config": {
                    "initial_balance": config.portfolio_config.initial_balance,
                    "leverage": config.portfolio_config.leverage,
                    "max_margin_utilization": config.portfolio_config.max_margin_utilization,
                },
            },
            "timing_policy": BacktestEngine.timing_policy,
            "folds": folds_report,
            "aggregate": {
                "num_folds": len(folds),
                "profitable_folds": sum(1 for f in folds if f.net_pnl > 0),
                "losing_folds": sum(1 for f in folds if f.net_pnl < 0),
                "average_fold_return": average_fold_return,
                "median_fold_return": median_fold_return,
                "best_fold": best_fold.fold_id if best_fold else None,
                "worst_fold": worst_fold.fold_id if worst_fold else None,
                "best_fold_net_pnl": best_fold.net_pnl if best_fold else None,
                "worst_fold_net_pnl": worst_fold.net_pnl if worst_fold else None,
                "sum_fold_net_pnl": sum_fold_net_pnl,
                "average_drawdown": average_drawdown,
                "average_closed_trades_per_fold": average_closed_trades_per_fold,
            },
        }

def run_walk_forward(
    *,
    config: WalkForwardConfig,
    catalog: DatasetCatalog | None = None,
    registry: ResearchRunRegistry | None = None,
    register_run: bool = True,
) -> WalkForwardResult:
    """Convenience function to run a walk-forward validation.

    Parameters
    ----------
    config : WalkForwardConfig
        Walk-forward configuration.
    catalog : DatasetCatalog | None
        Catalog instance. Defaults to a new catalog at the standard path.
    registry : ResearchRunRegistry | None
        Registry instance for run registration. Defaults to a new registry
        at the standard path when ``register_run`` is True.
    register_run : bool
        Whether to register the completed run in the Experiment Registry
        after report export. Defaults to True.

    Returns
    -------
    WalkForwardResult
        Structured walk-forward result.
    """
    engine = WalkForwardEngine(config=config, catalog=catalog)
    return engine.run()


__all__: list[str] = [
    "WalkForwardError",
    "InsufficientFoldDataError",
    "WalkForwardConfig",
    "FoldDefinition",
    "FoldResult",
    "WalkForwardResult",
    "WalkForwardEngine",
    "run_walk_forward",
    "_generate_folds",
]
