"""Walk-forward launch endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Launches a walk-forward validation through the existing WalkForwardEngine,
registers the result in the Experiment Registry, and returns the run
details.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException

from ..deps import get_catalog, get_registry
from ..schemas import WalkForwardRequest, WalkForwardResponse

router = APIRouter()


@router.post(
    "/runs/walk-forward",
    response_model=WalkForwardResponse,
    summary="Run walk-forward validation",
    description="Launches a walk-forward validation through the existing "
    "WalkForwardEngine, registers the result in the Experiment Registry, "
    "and returns the run details.",
)
async def run_walk_forward(request: WalkForwardRequest) -> WalkForwardResponse:
    """Launch a walk-forward validation."""
    from vexora.data.catalog import DatasetCatalog
    from vexora.quant.backtest.costs import TradingCostConfig
    from vexora.quant.backtest.costs import PortfolioConfig
    from vexora.quant.backtest.research.strategy import SMACrossoverStrategy
    from vexora.quant.backtest.research.walkforward import (
        WalkForwardConfig,
        run_walk_forward,
    )
    from vexora.quant.backtest.research.report import (
        build_research_report,
        export_report,
    )

    catalog = get_catalog()
    registry = get_registry()

    try:
        # Validate dataset exists
        datasets = catalog.list_datasets()
        dataset_ids = {d["dataset_id"] for d in datasets}
        if request.dataset_id not in dataset_ids:
            raise HTTPException(
                status_code=404,
                detail=f"OHLCV dataset {request.dataset_id} not found",
            )

        # Validate funding dataset if provided
        if request.funding_dataset_id is not None:
            funding_datasets = catalog.list_funding_datasets()
            funding_ids = {d["dataset_id"] for d in funding_datasets}
            if request.funding_dataset_id not in funding_ids:
                raise HTTPException(
                    status_code=404,
                    detail=f"Funding dataset {request.funding_dataset_id} not found",
                )

        # Build strategy
        strategy = SMACrossoverStrategy(
            symbol=request.symbol,
            fast_window=request.fast_window,
            slow_window=request.slow_window,
            quantity=request.quantity,
            stop_loss_pct=request.stop_loss_pct,
            take_profit_pct=request.take_profit_pct,
        )

        # Build cost config
        cost_config = TradingCostConfig(
            taker_fee_rate=request.taker_fee_rate,
            slippage_rate=request.slippage_rate,
        )

        # Build portfolio config
        portfolio_config = PortfolioConfig(
            initial_balance=request.initial_balance,
            leverage=request.leverage,
            max_margin_utilization=request.max_margin_utilization,
        )

        # Build walk-forward config
        wf_config = WalkForwardConfig(
            dataset_id=request.dataset_id,
            symbol=request.symbol,
            tf_minutes=request.tf_minutes,
            lookback_days=request.lookback_days,
            test_days=request.test_days,
            step_days=request.step_days,
            initial_balance=request.initial_balance,
            leverage=request.leverage,
            max_margin_utilization=request.max_margin_utilization,
            strategy=strategy,
            cost_config=cost_config,
            portfolio_config=portfolio_config,
            funding_dataset_id=request.funding_dataset_id,
        )

        # Run the walk-forward validation
        result = run_walk_forward(
            config=wf_config,
            catalog=catalog,
            register_run=False,
        )

        # Export the report
        report_dir = Path("reports")
        report_dir.mkdir(parents=True, exist_ok=True)

        research_report = build_research_report(
            result.report,
            dataset_id=result.dataset_id,
            strategy_parameters=result.strategy_parameters,
            symbol=result.symbol,
            timeframe_minutes=result.tf_minutes,
            cost_config=result.cost_config,
            portfolio_config=result.portfolio_config,
            funding_dataset_id=result.funding_dataset_id,
        )

        report_path = export_report(
            research_report, output_dir=report_dir
        )

        # Register the run
        registered = registry.register_walk_forward_run(
            result=result,
            report_path=report_path,
        )

        # Build summary metrics
        summary = {
            "num_folds": result.num_folds,
            "profitable_folds": result.profitable_folds,
            "losing_folds": result.losing_folds,
            "sum_fold_pnl": result.sum_fold_pnl,
            "average_fold_return": result.average_fold_return,
            "median_fold_return": result.median_fold_return,
            "average_drawdown": result.average_drawdown,
            "average_closed_trades_per_fold": result.average_closed_trades_per_fold,
        }

        return WalkForwardResponse(
            run_id=registered.run_id,
            status="completed",
            symbol=result.symbol,
            strategy_name=result.strategy_name,
            num_folds=result.num_folds,
            summary_metrics=summary,
            report_path=str(report_path),
            message="Walk-forward validation completed successfully",
        )

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        catalog.close()
        registry.close()


__all__: list[str] = ["router"]
