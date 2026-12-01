"""Backtest launch endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Launches a real historical backtest through the existing BacktestEngine,
registers the result in the Experiment Registry, and returns the run
details.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from ..deps import get_catalog, get_registry
from ..schemas import BacktestRequest, BacktestResponse
from vexora.quant.backtest.costs import PortfolioConfig, TradingCostConfig
from vexora.quant.backtest.research.report import (
    build_research_report,
    export_report,
)
from vexora.quant.backtest.research.strategy import SMACrossoverStrategy
from vexora.quant.backtest.research.runner import run_historical_backtest

router = APIRouter()


@router.post(
    "/runs/backtest",
    response_model=BacktestResponse,
    summary="Run a historical backtest",
    description="Launches a real historical backtest through the existing "
    "BacktestEngine, registers the result in the Experiment Registry, "
    "and returns the run details.",
)
async def run_backtest(request: BacktestRequest) -> BacktestResponse:
    """Launch a historical backtest."""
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

        # Run the backtest
        result = run_historical_backtest(
            symbol=request.symbol,
            tf_minutes=request.tf_minutes,
            strategy=strategy,
            dataset_id=request.dataset_id,
            funding_dataset_id=request.funding_dataset_id,
            cost_config=cost_config,
            portfolio_config=portfolio_config,
            catalog=catalog,
            register_run=False,  # We'll register manually with report path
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

        report_filename = f"research_report_{uuid4().hex}.json"
        report_path = export_report(
            research_report,
            output_dir=report_dir,
            filename=report_filename,
        )

        # Register the run
        registered = registry.register_backtest_run(
            result=result,
            report_path=report_path,
        )

        # Build summary metrics
        m = result.performance_metrics
        summary = {
            "total_net_pnl": m.total_net_pnl,
            "total_return_pct": m.total_return_pct,
            "total_fees": m.total_fees,
            "total_funding_pnl": m.total_funding_pnl,
            "closed_trades": m.closed_trades,
            "winning_trades": m.winning_trades,
            "losing_trades": m.losing_trades,
            "win_rate": m.win_rate,
            "profit_factor": m.profit_factor,
            "expectancy": m.expectancy,
            "max_drawdown_absolute": m.max_drawdown_absolute,
            "max_drawdown_pct": m.max_drawdown_pct,
            "sharpe_ratio": m.sharpe_ratio,
            "sortino_ratio": m.sortino_ratio,
            "open_position": result.report.get("open_position") is not None,
        }

        return BacktestResponse(
            run_id=registered.run_id,
            status="completed",
            symbol=result.symbol,
            strategy_name=result.strategy_name,
            summary_metrics=summary,
            report_path=str(report_path),
            message="Backtest completed successfully",
        )

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        catalog.close()
        registry.close()


__all__: list[str] = ["router"]
