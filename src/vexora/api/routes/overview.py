"""Overview endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Returns real overview information computed from the existing DatasetCatalog
and Experiment Registry — no fabricated metrics.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..deps import get_catalog, get_registry
from ..schemas import LatestRunSummary, OverviewResponse

router = APIRouter()


@router.get(
    "/overview",
    response_model=OverviewResponse,
    summary="Overview metrics",
    description="Returns real overview information computed from the "
    "DatasetCatalog and Experiment Registry.",
)
async def get_overview() -> OverviewResponse:
    """Get overview metrics for the dashboard."""
    catalog = get_catalog()
    registry = get_registry()

    # Count datasets
    ohlcv_datasets = catalog.list_datasets()
    funding_datasets = catalog.list_funding_datasets()

    # List runs
    runs = registry.list_runs(limit=10, offset=0)

    # Latest run
    latest_run: LatestRunSummary | None = None
    latest_run_timestamp: str | None = None

    # Always initialize metrics, including when no runs exist.
    selected_metrics: dict[str, float | None] = {}

    if runs:
        latest = runs[0]
        latest_run = LatestRunSummary(
            run_id=latest.run_id,
            run_type=latest.run_type,
            symbol=latest.symbol,
            strategy_name=latest.strategy_name,
            total_net_pnl=latest.total_net_pnl,
            total_return_pct=(latest.total_net_pnl / latest.initial_balance * 100.0)
            if latest.initial_balance and latest.initial_balance != 0
            else None,
            created_at_utc=latest.created_at_utc.isoformat(),
        )
        latest_run_timestamp = latest.created_at_utc.isoformat()

        selected_metrics = {
            "total_net_pnl": latest.total_net_pnl,
            "total_return_pct": (latest.total_net_pnl / latest.initial_balance * 100.0)
            if latest.initial_balance and latest.initial_balance != 0
            else None,
            "max_drawdown": latest.max_drawdown,
            "sharpe_ratio": latest.sharpe_ratio,
            "closed_trades": float(latest.closed_trades)
            if latest.closed_trades is not None
            else None,
        }

    return OverviewResponse(
        run_count=len(runs),
        ohlcv_dataset_count=len(ohlcv_datasets),
        funding_dataset_count=len(funding_datasets),
        latest_run=latest_run,
        latest_run_timestamp=latest_run_timestamp,
        selected_metrics=selected_metrics,
        recent_runs=[
            LatestRunSummary(
                run_id=r.run_id,
                run_type=r.run_type,
                symbol=r.symbol,
                strategy_name=r.strategy_name,
                total_net_pnl=r.total_net_pnl,
                total_return_pct=(r.total_net_pnl / r.initial_balance * 100.0)
                if r.initial_balance and r.initial_balance != 0
                else None,
                created_at_utc=r.created_at_utc.isoformat(),
            )
            for r in runs
        ],
    )


__all__: list[str] = ["router"]
