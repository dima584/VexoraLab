"""Deterministic report export for the research pipeline.

Phase 1.0 — Task 1.4: Historical Research Pipeline.

Exports backtest / research reports to a user-selected output directory:
- preserves the existing JSON report schema;
- includes dataset_id and strategy parameters in research metadata;
- never overwrites an existing report silently (no-clobber);
- no fabricated generated_at timestamp;
- atomic file publication (write to .tmp, then os.replace).
"""

from __future__ import annotations

import json
import os
import pathlib
from typing import Any

from ..analytics import export_backtest_report_json
from ..models import BacktestResult


def build_research_report(
    backtest_report: dict[str, Any],
    *,
    dataset_id: str | None,
    strategy_parameters: dict[str, Any],
    symbol: str,
    timeframe_minutes: int,
    cost_config: dict[str, Any] | None = None,
    portfolio_config: dict[str, Any] | None = None,
    funding_dataset_id: str | None = None,
) -> dict[str, Any]:
    """Wrap a backtest report with research metadata.

    The existing backtest report schema is preserved verbatim under the
    ``backtest_report`` key. Research metadata (dataset_id, strategy
    parameters, symbol, timeframe, cost config, portfolio config,
    funding dataset id) is added at the top level.

    Parameters
    ----------
    backtest_report : dict
        Output of :func:`vexora.quant.backtest.analytics.build_backtest_report`.
    dataset_id : str | None
        Registered dataset identifier (may be None).
    strategy_parameters : dict
        Strategy configuration used for the run.
    symbol : str
        Canonical Vexora symbol.
    timeframe_minutes : int
        Candle timeframe in minutes.
    cost_config : dict | None
        Trading cost configuration (taker_fee_rate, slippage_rate).
    portfolio_config : dict | None
        Portfolio configuration (initial_balance, leverage, max_margin_utilization).
    funding_dataset_id : str | None
        Registered funding dataset identifier (may be None).

    Returns
    -------
    dict
        Research report ready for JSON serialization.
    """
    return {
        "schema_version": "vexora.research.report.v1",
        "dataset_id": dataset_id,
        "symbol": symbol,
        "timeframe_minutes": timeframe_minutes,
        "strategy_parameters": strategy_parameters,
        "cost_config": cost_config,
        "portfolio_config": portfolio_config,
        "funding_dataset_id": funding_dataset_id,
        "backtest_report": backtest_report,
    }


def _default_filename(symbol: str, timeframe_minutes: int, dataset_id: str | None) -> str:
    safe = symbol.replace("/", "_").replace(":", "_")
    if dataset_id:
        return f"research_report_{safe}_{timeframe_minutes}min_{dataset_id[:12]}.json"
    return f"research_report_{safe}_{timeframe_minutes}min.json"


def export_report(
    report: dict[str, Any],
    *,
    output_dir: str | pathlib.Path,
    filename: str | None = None,
) -> pathlib.Path:
    """Atomically export a report dict to strict JSON.

    Parameters
    ----------
    report : dict
        Report dictionary (typically from :func:`build_research_report` or
        :func:`vexora.quant.backtest.analytics.build_backtest_report`).
    output_dir : str | pathlib.Path
        Destination directory (created if missing).
    filename : str | None
        Output filename. Defaults to a deterministic name derived from the
        report's symbol / timeframe / dataset_id.

    Returns
    -------
    pathlib.Path
        Path to the published report file.

    Raises
    ------
    FileExistsError
        If the target file already exists (no-clobber).
    ValueError
        If the report contains non-finite floats.
    """
    out_dir = pathlib.Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if filename is None:
        symbol = report.get("symbol", "unknown")
        tf = report.get("timeframe_minutes", 0)
        dataset_id = report.get("dataset_id")
        filename = _default_filename(symbol, tf, dataset_id)

    target = out_dir / filename
    if target.exists():
        raise FileExistsError(
            f"Report already exists and will not be overwritten: {target}"
        )

    # Strict JSON: allow_nan=False rejects NaN/Infinity.
    text = json.dumps(report, indent=2, allow_nan=False, sort_keys=False)
    text += "\n"

    staging = target.with_suffix(target.suffix + ".tmp")
    try:
        with open(staging, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(staging, target)
    except Exception:
        if staging.exists():
            staging.unlink(missing_ok=True)
        raise

    return target


def export_research_result(
    result: Any,
    *,
    output_dir: str | pathlib.Path,
    filename: str | None = None,
) -> pathlib.Path:
    """Export a :class:`ResearchResult` as a research report JSON file.

    Convenience wrapper that builds the research metadata wrapper around the
    backtest report and exports it atomically.
    """
    from .runner import ResearchResult

    if not isinstance(result, ResearchResult):
        raise TypeError("result must be a ResearchResult")

    backtest_report = result.report
    research_report = build_research_report(
        backtest_report,
        dataset_id=result.dataset_id,
        strategy_parameters=result.strategy_parameters,
        symbol=result.symbol,
        timeframe_minutes=result.tf_minutes,
        cost_config=result.cost_config,
        portfolio_config=result.portfolio_config,
        funding_dataset_id=result.funding_dataset_id,
    )
    return export_report(research_report, output_dir=output_dir, filename=filename)


def export_backtest_result(
    result: BacktestResult,
    *,
    output_dir: str | pathlib.Path,
    timeframe_minutes: int,
    filename: str | None = None,
) -> pathlib.Path:
    """Export a :class:`BacktestResult` as a strict JSON report file."""
    from ..analytics import build_backtest_report

    report = build_backtest_report(result, timeframe_minutes=timeframe_minutes)
    return export_report(report, output_dir=output_dir, filename=filename)


__all__: list[str] = [
    "build_research_report",
    "export_report",
    "export_research_result",
    "export_backtest_result",
]
