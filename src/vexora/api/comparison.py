"""Experiment comparison classification for the dashboard API.

Phase 5.1.1 — Backend Experiment Comparison Foundation.

This module turns a :class:`~vexora.quant.backtest.research.registry.
ExperimentComparison` (produced by the immutable Registry) into a richer,
human-readable assessment:

* an overall comparison class (``comparable`` / ``conditional`` /
  ``not_comparable``);
* per-metric comparability classifications;
* human-readable warnings and explicit incompatibility reasons;
* the configuration differences that matter for interpretation.

It performs **no** financial calculations and does not modify the Registry.
The only derived value it reads from disk is the canonical
``max_drawdown_pct`` already stored in the run's JSON report.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from vexora.quant.backtest.research.registry import (
    ExperimentComparison,
    ResearchRunRecord,
)

from .schemas import Comparability, ConfigDifference, MetricComparabilityEntry

# ----------------------------------------------------------------------
# Metric catalogue (the 14 required comparison metrics)
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class MetricSpec:
    """Static metadata for a comparison metric."""

    key: str
    label: str


COMPARISON_METRICS: tuple[MetricSpec, ...] = (
    MetricSpec("total_net_pnl", "Total Net PnL"),
    MetricSpec("total_return_pct", "Total Return %"),
    MetricSpec("initial_balance", "Initial Balance"),
    MetricSpec("final_equity", "Final Equity"),
    MetricSpec("max_drawdown", "Max Drawdown (absolute)"),
    MetricSpec("max_drawdown_pct", "Max Drawdown %"),
    MetricSpec("sharpe_ratio", "Sharpe Ratio"),
    MetricSpec("sortino_ratio", "Sortino Ratio"),
    MetricSpec("profit_factor", "Profit Factor"),
    MetricSpec("win_rate", "Win Rate"),
    MetricSpec("expectancy", "Expectancy"),
    MetricSpec("closed_trades", "Closed Trades"),
    MetricSpec("total_fees", "Total Fees"),
    MetricSpec("total_funding_pnl", "Funding PnL"),
)

# ----------------------------------------------------------------------
# Configuration dimensions
# ----------------------------------------------------------------------

# Dimensions that change *what* is being measured. A difference here makes the
# comparison fundamentally incomparable (not a controlled scenario).
_FUNDAMENTAL_DIMENSIONS: tuple[str, ...] = (
    "run_type",
    "symbol",
    "timeframe_minutes",
    "ohlcv_dataset_id",
    "strategy_name",
    "strategy_parameters",
)

# Dimensions that describe a controlled scenario. A difference here keeps the
# comparison meaningful but only conditionally (absolute figures may mislead).
_SCENARIO_DIMENSIONS: tuple[str, ...] = (
    "initial_balance",
    "portfolio_config",
    "leverage",
    "max_margin_utilization",
    "cost_config",
    "taker_fee_rate",
    "slippage_rate",
    "funding_dataset_id",
    "funding_timing_policy",
)

_DIMENSION_LABELS: dict[str, str] = {
    "run_type": "Run type",
    "symbol": "Symbol",
    "timeframe_minutes": "Timeframe",
    "ohlcv_dataset_id": "OHLCV dataset",
    "strategy_name": "Strategy name",
    "strategy_parameters": "Strategy parameters",
    "initial_balance": "Initial balance",
    "portfolio_config": "Portfolio configuration",
    "leverage": "Leverage",
    "max_margin_utilization": "Max margin utilization",
    "cost_config": "Cost configuration",
    "taker_fee_rate": "Taker fee rate",
    "slippage_rate": "Slippage rate",
    "funding_dataset_id": "Funding dataset",
    "funding_timing_policy": "Funding timing policy",
}

# Config-dict dimensions are decomposed into their scalar children for the
# per-metric rules; the dict itself is still reported as a difference.
_PORTFOLIO_CHILDREN = ("initial_balance", "leverage", "max_margin_utilization")
_COST_CHILDREN = ("taker_fee_rate", "slippage_rate")
_FUNDING_CHILDREN = ("funding_dataset_id", "funding_timing_policy")

# Metric sensitivity groups. ``capital``/``cost``/``funding`` differences make
# a metric ``not_comparable`` or ``conditional`` depending on the metric.
# These are the *group* names produced by :func:`_present_groups`.
_CAPITAL = frozenset({"capital"})
_COST = frozenset({"cost"})
_FUNDING = frozenset({"funding"})

# Per-metric rules for the ``conditional`` overall case: which groups force
# ``not_comparable`` and which merely make the metric ``conditional``.
# A metric absent from a group set defaults to ``comparable`` for that group.
_METRIC_RULES: dict[str, dict[str, frozenset[str]]] = {
    "total_net_pnl": {
        "not": _CAPITAL | _COST | _FUNDING,
    },
    "total_return_pct": {
        "cond": _CAPITAL | _COST | _FUNDING,
    },
    "initial_balance": {},  # descriptive config value — always comparable
    "final_equity": {
        "not": _CAPITAL | _COST | _FUNDING,
    },
    "max_drawdown": {
        "not": _CAPITAL,
        "cond": _COST | _FUNDING,
    },
    "max_drawdown_pct": {
        "cond": _CAPITAL | _COST | _FUNDING,
    },
    "sharpe_ratio": {
        "cond": _CAPITAL | _COST | _FUNDING,
    },
    "sortino_ratio": {
        "cond": _CAPITAL | _COST | _FUNDING,
    },
    "profit_factor": {
        "cond": _CAPITAL | _COST | _FUNDING,
    },
    "win_rate": {
        "cond": _CAPITAL | _COST | _FUNDING,
    },
    "expectancy": {
        "not": _CAPITAL | _COST,
        "cond": _FUNDING,
    },
    "closed_trades": {
        "cond": _CAPITAL | _COST | _FUNDING,
    },
    "total_fees": {
        "not": _COST | _CAPITAL,
        "cond": _FUNDING,
    },
    "total_funding_pnl": {
        "not": _FUNDING,
        "cond": _CAPITAL | _COST,
    },
}

# Human-readable reasons per metric for each severity, parameterised by the
# differing dimension labels.
_NOT_COMPARABLE_REASON = (
    "{label} is not comparable because {dims} differ across runs."
)
_CONDITIONAL_REASON = (
    "{label} is only conditionally comparable because {dims} differ; "
    "absolute values may be misleading."
)


# ----------------------------------------------------------------------
# Public result object
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class ComparisonAssessment:
    """Backend assessment of an :class:`ExperimentComparison`."""

    comparison_class: Comparability
    metric_comparability: list[MetricComparabilityEntry] = field(
        default_factory=list
    )
    warnings: list[str] = field(default_factory=list)
    differences: list[ConfigDifference] = field(default_factory=list)
    incompatibility_reasons: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------
# Dimension extraction
# ----------------------------------------------------------------------


def _stringify(value: object) -> str:
    """Deterministic, human-readable rendering of a config value."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, str)):
        return str(value)
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True, default=str)
    return repr(value)


def _dimension_value(record: ResearchRunRecord, dimension: str) -> object:
    """Extract a single configuration dimension from a run record."""
    if dimension == "run_type":
        return record.run_type
    if dimension == "symbol":
        return record.symbol
    if dimension == "timeframe_minutes":
        return record.timeframe_minutes
    if dimension == "ohlcv_dataset_id":
        return record.ohlcv_dataset_id
    if dimension == "strategy_name":
        return record.strategy_name
    if dimension == "strategy_parameters":
        return record.strategy_parameters
    if dimension == "initial_balance":
        return record.initial_balance
    if dimension == "portfolio_config":
        return record.portfolio_config
    if dimension == "leverage":
        return record.portfolio_config.get("leverage")
    if dimension == "max_margin_utilization":
        return record.portfolio_config.get("max_margin_utilization")
    if dimension == "cost_config":
        return record.cost_config
    if dimension == "taker_fee_rate":
        return record.cost_config.get("taker_fee_rate")
    if dimension == "slippage_rate":
        return record.cost_config.get("slippage_rate")
    if dimension == "funding_dataset_id":
        return record.funding_dataset_id
    if dimension == "funding_timing_policy":
        return record.funding_timing_policy
    raise KeyError(f"Unknown comparison dimension: {dimension!r}")


def _collect_differences(
    runs: Iterable[ResearchRunRecord],
) -> dict[str, list[str]]:
    """Return differing dimensions mapped to their distinct string values.

    Only dimensions with more than one distinct value are included. Dict
    dimensions are compared by their canonical JSON form.
    """
    runs = list(runs)
    differing: dict[str, list[str]] = {}
    if len(runs) < 2:
        return differing
    for dimension in _FUNDAMENTAL_DIMENSIONS + _SCENARIO_DIMENSIONS:
        seen: dict[str, None] = {}
        for record in runs:
            seen.setdefault(_stringify(_dimension_value(record, dimension)), None)
        if len(seen) > 1:
            differing[dimension] = list(seen.keys())
    return differing


def _present_groups(differing: dict[str, list[str]]) -> set[str]:
    """Map differing dimensions to the sensitivity groups they belong to.

    ``_collect_differences()`` reports both aggregate configuration
    dictionaries (``portfolio_config`` / ``cost_config``) and their scalar
    children, so both forms must be mapped to their group here.
    """
    groups: set[str] = set()
    for dimension in differing:
        if dimension == "portfolio_config" or dimension in _PORTFOLIO_CHILDREN:
            groups.add("capital")
        if dimension == "cost_config" or dimension in _COST_CHILDREN:
            groups.add("cost")
        if dimension in _FUNDING_CHILDREN:
            groups.add("funding")
    return groups


def _dims_phrase(differing: dict[str, list[str]]) -> str:
    """Render a comma-separated list of differing dimension labels."""
    labels = [
        _DIMENSION_LABELS.get(dim, dim)
        for dim in _FUNDAMENTAL_DIMENSIONS + _SCENARIO_DIMENSIONS
        if dim in differing
    ]
    return ", ".join(labels)


# ----------------------------------------------------------------------
# Metric classification
# ----------------------------------------------------------------------


def _classify_metric(
    spec: MetricSpec,
    overall: Comparability,
    differing: dict[str, list[str]],
) -> MetricComparabilityEntry:
    """Classify a single metric given the overall class and differences."""
    # ``initial_balance`` is a descriptive configuration value, not a
    # performance metric, so it is always comparable — even when the overall
    # comparison is not comparable due to fundamental differences.
    if spec.key == "initial_balance":
        return MetricComparabilityEntry(
            key=spec.key,
            label=spec.label,
            comparability=Comparability.comparable,
            reason=None,
        )
    if overall is Comparability.not_comparable:
        return MetricComparabilityEntry(
            key=spec.key,
            label=spec.label,
            comparability=Comparability.not_comparable,
            reason=(
                f"{spec.label} is not comparable because the runs differ in "
                f"{_dims_phrase(differing)}."
            ),
        )
    if overall is Comparability.comparable:
        return MetricComparabilityEntry(
            key=spec.key,
            label=spec.label,
            comparability=Comparability.comparable,
            reason=None,
        )

    # Conditional overall: apply per-metric sensitivity rules.
    rules = _METRIC_RULES.get(spec.key, {})
    groups = _present_groups(differing)
    not_groups = rules.get("not", frozenset())
    cond_groups = rules.get("cond", frozenset())

    if groups & not_groups:
        return MetricComparabilityEntry(
            key=spec.key,
            label=spec.label,
            comparability=Comparability.not_comparable,
            reason=_NOT_COMPARABLE_REASON.format(
                label=spec.label, dims=_dims_phrase(differing)
            ),
        )
    if groups & cond_groups:
        return MetricComparabilityEntry(
            key=spec.key,
            label=spec.label,
            comparability=Comparability.conditional,
            reason=_CONDITIONAL_REASON.format(
                label=spec.label, dims=_dims_phrase(differing)
            ),
        )
    return MetricComparabilityEntry(
        key=spec.key,
        label=spec.label,
        comparability=Comparability.comparable,
        reason=None,
    )


# ----------------------------------------------------------------------
# max_drawdown_pct loading (canonical report value only)
# ----------------------------------------------------------------------


def _report_sha256(path: Path) -> str:
    """SHA-256 of the exact report file bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_max_drawdown_pct(
    record: ResearchRunRecord,
) -> tuple[float | None, str | None]:
    """Load the canonical ``max_drawdown_pct`` from a run's JSON report.

    The value is read verbatim from
    ``backtest_report.performance.max_drawdown_pct``. It is **never** derived
    from ``max_drawdown_absolute / initial_balance`` (mathematically incorrect
    for this project's peak-to-trough drawdown definition).

    Returns
    -------
    tuple[float | None, str | None]
        ``(value, warning)``. ``value`` is ``None`` when the report is missing,
        unreadable, tampered (SHA-256 mismatch), or the metric is genuinely
        undefined. ``warning`` is a human-readable explanation when the value
        could not be trusted, otherwise ``None``.
    """
    raw_path = record.report_path
    if not raw_path:
        return None, f"Run {record.run_id}: no report path recorded."
    path = Path(raw_path)
    if not path.is_file():
        return None, f"Run {record.run_id}: report file not found."

    try:
        actual_sha = _report_sha256(path)
    except OSError:
        return None, f"Run {record.run_id}: report file could not be read."

    if record.report_sha256 and actual_sha != record.report_sha256:
        return (
            None,
            f"Run {record.run_id}: report SHA-256 mismatch; "
            "max_drawdown_pct not trusted.",
        )

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None, f"Run {record.run_id}: report is not valid JSON."

    if not isinstance(data, dict):
        return None, f"Run {record.run_id}: report structure is malformed."

    if "backtest_report" not in data:
        # Absent (e.g. a walk-forward report) — metric is simply undefined.
        return None, None
    backtest_report = data["backtest_report"]
    if not isinstance(backtest_report, dict):
        # Present but null or a non-dict value — malformed, do not trust.
        return None, f"Run {record.run_id}: report 'backtest_report' is malformed."

    if "performance" not in backtest_report:
        return None, None
    performance = backtest_report["performance"]
    if not isinstance(performance, dict):
        return None, f"Run {record.run_id}: report 'performance' is malformed."

    value = performance.get("max_drawdown_pct")
    if value is None:
        return None, None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, None
    if not math.isfinite(value):
        return None, None
    return float(value), None


# ----------------------------------------------------------------------
# Assessment entry point
# ----------------------------------------------------------------------


def assess_comparison(comparison: ExperimentComparison) -> ComparisonAssessment:
    """Build a full :class:`ComparisonAssessment` for a registry comparison."""
    runs = list(comparison.runs)
    differing = _collect_differences(runs)

    fundamental = [
        dim for dim in _FUNDAMENTAL_DIMENSIONS if dim in differing
    ]
    scenario = [dim for dim in _SCENARIO_DIMENSIONS if dim in differing]

    if fundamental:
        overall = Comparability.not_comparable
    elif scenario:
        overall = Comparability.conditional
    else:
        overall = Comparability.comparable

    # Differences (config dimensions relevant to interpretation).
    differences: list[ConfigDifference] = []
    for dimension in _FUNDAMENTAL_DIMENSIONS + _SCENARIO_DIMENSIONS:
        if dimension in differing:
            differences.append(
                ConfigDifference(
                    dimension=dimension,
                    label=_DIMENSION_LABELS.get(dimension, dimension),
                    values=differing[dimension],
                )
            )

    # Explicit reasons for incompatibility (fundamental differences).
    incompatibility_reasons: list[str] = []
    for dimension in fundamental:
        values = differing[dimension]
        incompatibility_reasons.append(
            f"{_DIMENSION_LABELS.get(dimension, dimension)} differs: "
            + " vs ".join(values)
        )

    # Warnings for conditional scenario differences.
    warnings: list[str] = []
    for dimension in scenario:
        values = differing[dimension]
        warnings.append(
            f"{_DIMENSION_LABELS.get(dimension, dimension)} differs across "
            "runs: " + " vs ".join(values) + "."
        )
    if overall is Comparability.conditional:
        warnings.append(
            "Comparison is conditional: runs share the same market/strategy "
            "but differ in capital, cost, or funding configuration. Absolute "
            "figures may be misleading."
        )

    metric_comparability = [
        _classify_metric(spec, overall, differing)
        for spec in COMPARISON_METRICS
    ]

    return ComparisonAssessment(
        comparison_class=overall,
        metric_comparability=metric_comparability,
        warnings=warnings,
        differences=differences,
        incompatibility_reasons=incompatibility_reasons,
    )


__all__: list[str] = [
    "COMPARISON_METRICS",
    "ComparisonAssessment",
    "MetricSpec",
    "assess_comparison",
    "load_max_drawdown_pct",
]