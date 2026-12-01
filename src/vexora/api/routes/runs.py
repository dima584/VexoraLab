"""Run listing endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Lists registered research runs with filtering and pagination support.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from ..deps import get_registry
from ..schemas import RunListResponse, RunSummary

router = APIRouter()


@router.get(
    "/runs",
    response_model=RunListResponse,
    summary="List research runs",
    description="Lists registered research runs with optional filtering "
    "by run type, symbol, strategy, dataset ID, and date range.",
)
async def list_runs(
    run_type: str | None = Query(
        None, description="Filter by run type (backtest or walk_forward)"
    ),
    symbol: str | None = Query(None, description="Filter by symbol"),
    strategy: str | None = Query(None, description="Filter by strategy name"),
    ohlcv_dataset_id: str | None = Query(
        None, description="Filter by OHLCV dataset ID"
    ),
    funding_dataset_id: str | None = Query(
        None, description="Filter by funding dataset ID"
    ),
    created_after: str | None = Query(
        None, description="Filter runs created after this UTC timestamp (ISO-8601)"
    ),
    created_before: str | None = Query(
        None, description="Filter runs created before this UTC timestamp (ISO-8601)"
    ),
    limit: int = Query(50, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> RunListResponse:
    """List research runs with optional filtering and pagination."""
    registry = get_registry()

    runs = registry.list_runs(
        run_type=run_type,
        symbol=symbol,
        timeframe_minutes=None,  # Not filterable by timeframe via this endpoint
        strategy_name=strategy,
        ohlcv_dataset_id=ohlcv_dataset_id,
        funding_dataset_id=funding_dataset_id,
        created_after=created_after,
        created_before=created_before,
        limit=limit,
        offset=offset,
    )

    run_summaries = [
        RunSummary(
            run_id=r.run_id,
            run_type=r.run_type,
            symbol=r.symbol,
            strategy_name=r.strategy_name,
            strategy_parameters=r.strategy_parameters,
            total_net_pnl=r.total_net_pnl,
            total_return_pct=(r.total_net_pnl / r.initial_balance * 100.0)
            if r.initial_balance and r.initial_balance != 0
            else None,
            max_drawdown=r.max_drawdown,
            sharpe_ratio=r.sharpe_ratio,
            closed_trades=r.closed_trades,
            created_at_utc=r.created_at_utc.isoformat(),
        )
        for r in runs
    ]

    # Note: the registry doesn't return total count separately, so we use
    # the length of the returned list. For large datasets, this could be
    # optimized with a count query.
    return RunListResponse(
        runs=run_summaries,
        total=len(run_summaries),
        limit=limit,
        offset=offset,
    )


__all__: list[str] = ["router"]
