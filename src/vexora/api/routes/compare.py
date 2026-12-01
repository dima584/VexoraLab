"""Comparison endpoint for the Alpha Research Dashboard API.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.
Phase 5.1.1 — Backend Experiment Comparison Foundation.

Compares two or more registered research runs side by side, flagging
configuration differences explicitly and attaching metric-level comparability
information. This module is a thin serialization layer: all classification is
delegated to :mod:`vexora.api.comparison` and all run data originates from the
immutable Registry.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..comparison import assess_comparison, load_max_drawdown_pct
from ..deps import get_registry
from ..schemas import (
    Comparability,
    ComparisonRequest,
    ComparisonResponse,
    RunComparisonRow,
)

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

    # Raises RunNotFoundError (handled globally -> 404) for unknown IDs.
    comparison = registry.compare_runs(tuple(request.run_ids))
    assessment = assess_comparison(comparison)

    warnings = list(assessment.warnings)
    rows: list[RunComparisonRow] = []
    for run in comparison.runs:
        max_drawdown_pct, dd_warning = load_max_drawdown_pct(run)
        if dd_warning is not None:
            warnings.append(dd_warning)
        rows.append(
            RunComparisonRow(
                run_id=run.run_id,
                run_type=run.run_type,
                symbol=run.symbol,
                strategy_name=run.strategy_name,
                strategy_parameters=run.strategy_parameters,
                initial_balance=run.initial_balance,
                final_equity=run.final_equity,
                total_net_pnl=run.total_net_pnl,
                total_return_pct=run.return_pct,
                total_fees=run.total_fees,
                total_funding_pnl=run.funding_pnl,
                closed_trades=run.closed_trades,
                win_rate=run.win_rate,
                profit_factor=run.profit_factor,
                expectancy=run.expectancy,
                max_drawdown=run.max_drawdown,
                max_drawdown_pct=max_drawdown_pct,
                sharpe_ratio=run.sharpe_ratio,
                sortino_ratio=run.sortino_ratio,
                num_folds=run.num_folds,
                profitable_folds=run.profitable_folds,
                losing_folds=run.losing_folds,
                sum_fold_pnl=run.sum_fold_pnl,
                cost_config=run.cost_config,
                portfolio_config=run.portfolio_config,
                funding_dataset_id=run.funding_dataset_id,
            )
        )

    # The Registry's ``compatible`` flag only covers a subset of fundamental
    # dimensions (it ignores run_type). Reconcile it with the assessment so a
    # run_type-only difference is not reported as compatible. Conditional
    # (scenario) comparisons remain compatible.
    compatible = (
        comparison.compatible
        and assessment.comparison_class is not Comparability.not_comparable
    )

    return ComparisonResponse(
        run_ids=comparison.run_ids,
        compatible=compatible,
        incompatibility_notes=list(comparison.incompatibility_notes),
        runs=rows,
        comparison_class=assessment.comparison_class,
        metric_comparability=assessment.metric_comparability,
        warnings=warnings,
        differences=assessment.differences,
        incompatibility_reasons=assessment.incompatibility_reasons,
    )


__all__: list[str] = ["router"]