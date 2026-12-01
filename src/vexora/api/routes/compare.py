"""Comparison endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Compares two or more registered research runs side by side.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..deps import get_registry
from ..schemas import ComparisonRequest, ComparisonResponse

router = APIRouter()


@router.post(
    "/runs/compare",
    response_model=ComparisonResponse,
    summary="Compare research runs",
    description="Compares two or more registered research runs side by "
    "side, flagging configuration differences explicitly.",
)
async def compare_runs(request: ComparisonRequest) -> ComparisonResponse:
    """Compare multiple research runs."""
    registry = get_registry()

    try:
        comparison = registry.compare_runs(tuple(request.run_ids))
    except Exception as exc:
        registry.close()
        raise

    rows = []
    for run in comparison.runs:
        rows.append(
            {
                "run_id": run.run_id,
                "run_type": run.run_type,
                "symbol": run.symbol,
                "strategy_name": run.strategy_name,
                "strategy_parameters": run.strategy_parameters,
                "initial_balance": run.initial_balance,
                "final_equity": run.final_equity,
                "total_net_pnl": run.total_net_pnl,
                "total_return_pct": run.return_pct,
                "total_fees": run.total_fees,
                "total_funding_pnl": run.funding_pnl,
                "closed_trades": run.closed_trades,
                "win_rate": run.win_rate,
                "profit_factor": run.profit_factor,
                "expectancy": run.expectancy,
                "max_drawdown": run.max_drawdown,
                "sharpe_ratio": run.sharpe_ratio,
                "sortino_ratio": run.sortino_ratio,
                "num_folds": run.num_folds,
                "profitable_folds": run.profitable_folds,
                "losing_folds": run.losing_folds,
                "sum_fold_pnl": run.sum_fold_pnl,
            }
        )

    return ComparisonResponse(
        run_ids=comparison.run_ids,
        compatible=comparison.compatible,
        incompatibility_notes=list(comparison.incompatibility_notes),
        runs=rows,
    )


__all__: list[str] = ["router"]
