"""Performance analytics for completed backtests.

Phase 1.0 — Task 1.3: Performance Analytics MVP.

Provides immutable performance metrics, a deterministic report builder, and
strict JSON serialization for a :class:`vexora.quant.backtest.BacktestResult`.

All calculations use only the Python standard library. Metrics that are
undefined (e.g. no closed trades, no losing trades, zero variance) are
represented as ``None`` — never ``NaN`` or ``Infinity``.
"""

from __future__ import annotations

import datetime
import json
import math
import statistics
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from typing import Any

from .engine import BacktestEngine
from .models import BacktestResult, EquitySnapshot, ExecutedTrade, OpenPosition

_UTC = datetime.timezone.utc

_SECONDS_PER_DAY = 86400


@dataclass(frozen=True)
class PerformanceMetrics:
    """Immutable performance metrics for a completed backtest.

    Trade statistics are derived from ``ExecutedTrade.net_pnl`` (actual net
    PnL after fees). Equity-based metrics are derived from the
    ``EquitySnapshot`` series.

    Undefined metrics are ``None``.
    """

    # ------------------------------------------------------------------
    # Capital
    # ------------------------------------------------------------------
    initial_balance: float
    final_equity: float
    total_net_pnl: float
    total_return_pct: float | None

    # ------------------------------------------------------------------
    # Realized / unrealized / fees / funding
    # ------------------------------------------------------------------
    realized_net_pnl: float
    unrealized_pnl: float
    total_fees: float
    total_funding_pnl: float
    funding_payments_count: int
    # Gross PnL components (before fees/funding) for reconciliation.
    realized_gross_pnl: float
    unrealized_gross_pnl: float

    # ------------------------------------------------------------------
    # Trade statistics
    # ------------------------------------------------------------------
    closed_trades: int
    winning_trades: int
    losing_trades: int
    breakeven_trades: int
    win_rate: float | None
    average_win: float | None
    average_loss: float | None
    profit_factor: float | None
    expectancy: float | None

    # ------------------------------------------------------------------
    # Drawdown
    # ------------------------------------------------------------------
    max_drawdown_absolute: float
    max_drawdown_pct: float | None
    max_drawdown_peak_timestamp: datetime.datetime | None
    max_drawdown_trough_timestamp: datetime.datetime | None

    # ------------------------------------------------------------------
    # Risk-adjusted returns
    # ------------------------------------------------------------------
    sharpe_ratio: float | None
    sortino_ratio: float | None


def _period_returns(equities: list[float]) -> list[float]:
    """Period returns from consecutive equity values: (e_t - e_{t-1}) / e_{t-1}."""
    returns: list[float] = []
    for i in range(1, len(equities)):
        prev = equities[i - 1]
        if prev == 0.0:
            returns.append(0.0 if equities[i] == 0.0 else math.inf)
        else:
            returns.append((equities[i] - prev) / prev)
    return returns


def _validate_equity_snapshot_intervals(
    snapshots: tuple[EquitySnapshot, ...], timeframe_minutes: int
) -> None:
    """Validate that snapshot timestamps are strictly chronological and
    spaced by exactly ``timeframe_minutes``. Raises ValueError otherwise.

    Irregular observations must not be silently annualized as equally
    spaced.
    """
    expected_delta = datetime.timedelta(minutes=timeframe_minutes)
    previous: datetime.datetime | None = None
    for snap in snapshots:
        ts = snap.timestamp_utc
        if ts.tzinfo is None:
            raise ValueError(
                f"equity snapshot timestamp {ts!r} is not UTC-aware"
            )
        if previous is not None:
            if ts <= previous:
                raise ValueError(
                    "equity snapshots are not strictly chronological"
                )
            if ts - previous != expected_delta:
                raise ValueError(
                    "equity snapshot intervals are irregular; expected "
                    f"{timeframe_minutes} minutes between snapshots"
                )
        previous = ts


def _drawdown(
    snapshots: tuple[EquitySnapshot, ...],
) -> tuple[float, float | None, datetime.datetime | None, datetime.datetime | None]:
    """Peak-to-trough drawdown from the chronological equity curve.

    Returns (max_drawdown_absolute, max_drawdown_pct, peak_timestamp,
    trough_timestamp). Percentage is relative to the peak equity at which the
    maximum drawdown is measured.
    """
    if not snapshots:
        return 0.0, None, None, None

    equities = [s.equity for s in snapshots]
    timestamps = [s.timestamp_utc for s in snapshots]

    peak_value = equities[0]
    peak_ts = timestamps[0]
    max_dd = 0.0
    max_dd_peak_value = peak_value
    max_dd_peak_ts = peak_ts
    max_dd_trough_ts = timestamps[0]

    for i in range(1, len(equities)):
        if equities[i] > peak_value:
            peak_value = equities[i]
            peak_ts = timestamps[i]
        dd = peak_value - equities[i]
        if dd > max_dd:
            max_dd = dd
            max_dd_peak_value = peak_value
            max_dd_peak_ts = peak_ts
            max_dd_trough_ts = timestamps[i]

    if max_dd_peak_value != 0.0:
        max_dd_pct = max_dd / max_dd_peak_value * 100.0
    else:
        max_dd_pct = None

    return max_dd, max_dd_pct, max_dd_peak_ts, max_dd_trough_ts


def _sharpe_sortino(
    returns: list[float],
    periods_per_year: float,
    mar: float = 0.0,
) -> tuple[float | None, float | None]:
    """Sharpe and Sortino ratios.

    Sharpe uses the sample standard deviation. Sortino uses the downside
    deviation relative to ``mar``. Returns (None, None) when there are
    insufficient observations or a zero denominator.
    """
    if len(returns) < 2:
        return None, None

    mean_return = statistics.mean(returns)

    # Sharpe: sample standard deviation (n - 1).
    try:
        sample_std = statistics.stdev(returns)
    except statistics.StatisticsError:
        sample_std = 0.0
    if sample_std == 0.0 or not math.isfinite(sample_std):
        sharpe = None
    else:
        sharpe = mean_return / sample_std * math.sqrt(periods_per_year)

    # Sortino: downside deviation relative to MAR.
    downside = [min(r - mar, 0.0) for r in returns]
    downside_var = statistics.mean(d * d for d in downside)
    downside_dev = math.sqrt(downside_var)
    if downside_dev == 0.0 or not math.isfinite(downside_dev):
        sortino = None
    else:
        sortino = mean_return / downside_dev * math.sqrt(periods_per_year)

    return sharpe, sortino


def calculate_performance(
    result: BacktestResult,
    *,
    timeframe_minutes: int,
) -> PerformanceMetrics:
    """Calculate performance metrics from a completed backtest result.

    Parameters
    ----------
    result : BacktestResult
        Completed backtest result.
    timeframe_minutes : int
        Candle timeframe in minutes, used for annualization of risk metrics.

    Returns
    -------
    PerformanceMetrics
        Immutable metrics. Undefined values are ``None``.
    """
    if not isinstance(timeframe_minutes, int) or isinstance(timeframe_minutes, bool):
        raise ValueError("timeframe_minutes must be an integer")
    if timeframe_minutes <= 0:
        raise ValueError("timeframe_minutes must be positive")

    snapshots = tuple(result.equity_curve)
    _validate_equity_snapshot_intervals(snapshots, timeframe_minutes)

    if not snapshots:
        initial_balance = 0.0
        final_equity = 0.0
    else:
        initial_balance = snapshots[0].wallet_balance
        final_equity = snapshots[-1].equity

    total_net_pnl = final_equity - initial_balance
    total_return_pct: float | None = None
    if initial_balance != 0.0:
        total_return_pct = total_net_pnl / initial_balance * 100.0

    trades = tuple(result.trades)
    closed_trades = len(trades)

    net_pnls = [t.net_pnl for t in trades]
    wins = [p for p in net_pnls if p > 0.0]
    losses = [p for p in net_pnls if p < 0.0]
    breakevens = [p for p in net_pnls if p == 0.0]

    winning_trades = len(wins)
    losing_trades = len(losses)
    breakeven_trades = len(breakevens)

    win_rate: float | None = None
    if closed_trades > 0:
        win_rate = winning_trades / closed_trades

    average_win: float | None = None
    if wins:
        average_win = statistics.fmean(wins)

    average_loss: float | None = None
    if losses:
        average_loss = statistics.fmean(losses)  # already negative

    profit_factor: float | None = None
    if losses:
        profit_factor = sum(wins) / abs(sum(losses))

    expectancy: float | None = None
    if closed_trades > 0:
        expectancy = statistics.fmean(net_pnls)

    realized_net_pnl = sum(net_pnls, 0.0)
    unrealized_pnl = (
        result.open_position.unrealized_pnl if result.open_position is not None else 0.0
    )
    total_fees = result.total_fees
    total_funding_pnl = result.total_funding_pnl
    funding_payments_count = result.funding_payments_count
    realized_gross_pnl = result.realized_gross_pnl
    unrealized_gross_pnl = result.unrealized_gross_pnl

    # Drawdown.
    (
        max_drawdown_absolute,
        max_drawdown_pct,
        dd_peak_ts,
        dd_trough_ts,
    ) = _drawdown(snapshots)

    # Sharpe / Sortino.
    equities = [s.equity for s in snapshots]
    returns = _period_returns(equities)
    periods_per_year = 365.0 * 24.0 * 60.0 / timeframe_minutes
    sharpe_ratio, sortino_ratio = _sharpe_sortino(returns, periods_per_year)

    # Sanity: never emit NaN / Infinity.
    for value in (
        total_return_pct,
        average_win,
        average_loss,
        profit_factor,
        expectancy,
        max_drawdown_pct,
        sharpe_ratio,
        sortino_ratio,
        total_funding_pnl,
    ):
        if value is not None and not math.isfinite(value):
            raise ValueError(f"non-finite metric value: {value!r}")

    # Accounting reconciliation identity:
    # final_equity - initial_balance = realized_gross_pnl +
    #     unrealized_gross_pnl - total_fees + total_funding_pnl
    # Only validate when gross PnL components are explicitly set
    # (results from BacktestEngine). Manually constructed results may
    # not have these fields populated.
    if realized_gross_pnl is not None and unrealized_gross_pnl is not None:
        reconciled_pnl = (
            realized_gross_pnl
            + unrealized_gross_pnl
            - total_fees
            + total_funding_pnl
        )
        actual_pnl = final_equity - initial_balance
        if not math.isclose(reconciled_pnl, actual_pnl, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(
                "accounting reconciliation failed: "
                f"realized_gross_pnl({realized_gross_pnl}) + "
                f"unrealized_gross_pnl({unrealized_gross_pnl}) - "
                f"total_fees({total_fees}) + total_funding_pnl({total_funding_pnl}) "
                f"= {reconciled_pnl}, but final_equity - initial_balance = {actual_pnl}"
            )

    return PerformanceMetrics(
        initial_balance=initial_balance,
        final_equity=final_equity,
        total_net_pnl=total_net_pnl,
        total_return_pct=total_return_pct,
        realized_net_pnl=realized_net_pnl,
        unrealized_pnl=unrealized_pnl,
        total_fees=total_fees,
        total_funding_pnl=total_funding_pnl,
        funding_payments_count=funding_payments_count,
        realized_gross_pnl=realized_gross_pnl,
        unrealized_gross_pnl=unrealized_gross_pnl,
        closed_trades=closed_trades,
        winning_trades=winning_trades,
        losing_trades=losing_trades,
        breakeven_trades=breakeven_trades,
        win_rate=win_rate,
        average_win=average_win,
        average_loss=average_loss,
        profit_factor=profit_factor,
        expectancy=expectancy,
        max_drawdown_absolute=max_drawdown_absolute,
        max_drawdown_pct=max_drawdown_pct,
        max_drawdown_peak_timestamp=dd_peak_ts,
        max_drawdown_trough_timestamp=dd_trough_ts,
        sharpe_ratio=sharpe_ratio,
        sortino_ratio=sortino_ratio,
    )


# ----------------------------------------------------------------------
# JSON serialization helpers
# ----------------------------------------------------------------------


def _isoformat(dt: datetime.datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_UTC)
    return dt.isoformat()


def _to_jsonable(obj: Any) -> Any:
    """Recursively convert dataclasses / enums / datetimes to JSON-safe values."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        if isinstance(obj, float) and not math.isfinite(obj):
            raise ValueError(f"non-finite float not allowed in JSON: {obj!r}")
        return obj
    if isinstance(obj, datetime.datetime):
        return _isoformat(obj)
    if isinstance(obj, Enum):
        return obj.value
    if is_dataclass(obj):
        return {f.name: _to_jsonable(getattr(obj, f.name)) for f in fields(obj)}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [_to_jsonable(item) for item in obj]
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    raise TypeError(f"object of type {type(obj).__name__} is not JSON serializable")


def _build_execution_diagnostics(
    result: BacktestResult,
) -> dict[str, Any]:
    """Build execution diagnostics from a backtest result.

    Distinguishes signals that were accepted (entry opened), rejected
    (explicit reason), or left unfilled (no eligible candle). Does not
    fabricate rejection reasons or infer executions from signal count.
    """
    trades = tuple(result.trades)
    rejected = tuple(result.rejected_signals)
    unfilled = tuple(result.unfilled_signals)

    accepted_count = len(trades) + (1 if result.open_position is not None else 0)
    rejected_count = len(rejected)
    unfilled_count = len(unfilled)
    total_generated = accepted_count + rejected_count + unfilled_count

    # Group rejection reasons.
    reason_counts: dict[str, int] = {}
    for r in rejected:
        key = r.reason.split(":")[0].strip()
        reason_counts[key] = reason_counts.get(key, 0) + 1

    # Per-signal rejection details.
    rejection_details = [
        {
            "signal_timestamp_utc": _isoformat(r.signal.timestamp_utc),
            "side": r.signal.side.value,
            "quantity": r.signal.quantity,
            "reason": r.reason,
        }
        for r in rejected
    ]

    # Unfilled signal details.
    unfilled_details = [
        {
            "signal_timestamp_utc": _isoformat(s.timestamp_utc),
            "side": s.side.value,
            "quantity": s.quantity,
        }
        for s in unfilled
    ]

    return {
        "total_signals_generated": total_generated,
        "accepted_signals": accepted_count,
        "rejected_signals": rejected_count,
        "unfilled_signals": unfilled_count,
        "rejection_reasons": reason_counts,
        "rejection_details": rejection_details,
        "unfilled_details": unfilled_details,
        "executed_trades": len(trades),
        "open_position": result.open_position is not None,
    }


def build_backtest_report(
    result: BacktestResult,
    *,
    timeframe_minutes: int,
) -> dict[str, Any]:
    """Build a deterministic, JSON-serializable backtest report dictionary.

    Parameters
    ----------
    result : BacktestResult
        Completed backtest result.
    timeframe_minutes : int
        Candle timeframe in minutes.

    Returns
    -------
    dict
        Report with schema_version, symbol, timeframe_minutes, performance
        metrics, trade summary, individual trades, equity curve, and open
        position (if any).
    """
    metrics = calculate_performance(result, timeframe_minutes=timeframe_minutes)
    trades = tuple(result.trades)

    report: dict[str, Any] = {
        "schema_version": "vexora.backtest.report.v1",
        "symbol": result.symbol,
        "timeframe_minutes": timeframe_minutes,
        "timing_policy": BacktestEngine.timing_policy,
        "performance": _to_jsonable(metrics),
        "trade_summary": {
            "closed_trades": metrics.closed_trades,
            "winning_trades": metrics.winning_trades,
            "losing_trades": metrics.losing_trades,
            "breakeven_trades": metrics.breakeven_trades,
            "win_rate": metrics.win_rate,
            "average_win": metrics.average_win,
            "average_loss": metrics.average_loss,
            "profit_factor": metrics.profit_factor,
            "expectancy": metrics.expectancy,
        },
        "funding_summary": {
            "total_funding_pnl": metrics.total_funding_pnl,
            "funding_payments_count": metrics.funding_payments_count,
        },
        "reconciliation": {
            "realized_gross_pnl": metrics.realized_gross_pnl,
            "unrealized_gross_pnl": metrics.unrealized_gross_pnl,
            "realized_net_pnl": metrics.realized_net_pnl,
            "total_fees": metrics.total_fees,
            "total_funding_pnl": metrics.total_funding_pnl,
            "final_equity_minus_initial_balance": metrics.final_equity
            - metrics.initial_balance,
            "identity_holds": (
                metrics.realized_gross_pnl is not None
                and metrics.unrealized_gross_pnl is not None
                and math.isclose(
                    metrics.realized_gross_pnl
                    + metrics.unrealized_gross_pnl
                    - metrics.total_fees
                    + metrics.total_funding_pnl,
                    metrics.final_equity - metrics.initial_balance,
                    rel_tol=1e-9,
                    abs_tol=1e-9,
                )
            ),
        },
        "execution_diagnostics": _build_execution_diagnostics(result),
        "trades": [
            {
                "symbol": t.symbol,
                "side": t.side.value,
                "entry_price": t.entry_price,
                "exit_price": t.exit_price,
                "quantity": t.quantity,
                "entry_timestamp_utc": _isoformat(t.entry_timestamp_utc),
                "exit_timestamp_utc": _isoformat(t.exit_timestamp_utc),
                "exit_reason": t.exit_reason.value,
                "gross_pnl": t.gross_pnl,
                "reference_entry_price": t.reference_entry_price,
                "reference_exit_price": t.reference_exit_price,
                "actual_entry_price": t.actual_entry_price,
                "actual_exit_price": t.actual_exit_price,
                "entry_fee": t.entry_fee,
                "exit_fee": t.exit_fee,
                "total_fees": t.total_fees,
                "funding_pnl": t.funding_pnl,
                "net_pnl": t.net_pnl,
            }
            for t in trades
        ],
        "equity_curve": [
            {
                "timestamp_utc": _isoformat(s.timestamp_utc),
                "wallet_balance": s.wallet_balance,
                "equity": s.equity,
                "realized_pnl": s.realized_pnl,
                "unrealized_pnl": s.unrealized_pnl,
                "used_margin": s.used_margin,
                "available_margin": s.available_margin,
                "cumulative_fees": s.cumulative_fees,
                "cumulative_funding_pnl": s.cumulative_funding_pnl,
            }
            for s in result.equity_curve
        ],
    }

    if result.open_position is not None:
        p = result.open_position.position
        mark_to_market_pnl = result.open_position.unrealized_pnl - result.open_position.funding_pnl
        report["open_position"] = {
            "symbol": p.symbol,
            "side": p.side.value,
            "entry_price": p.entry_price,
            "quantity": p.quantity,
            "entry_timestamp_utc": _isoformat(p.entry_timestamp_utc),
            "mark_price": result.open_position.mark_price,
            "mark_timestamp_utc": _isoformat(result.open_position.mark_timestamp_utc),
            "unrealized_pnl": result.open_position.unrealized_pnl,
            "unrealized_trading_pnl": mark_to_market_pnl,
            "funding_pnl": result.open_position.funding_pnl,
            "funding_payments_count": result.open_position.funding_payments_count,
        }
    else:
        report["open_position"] = None

    return report


def export_backtest_report_json(
    result: BacktestResult,
    *,
    timeframe_minutes: int,
    indent: int = 2,
) -> str:
    """Serialize a backtest report to strict JSON.

    Parameters
    ----------
    result : BacktestResult
        Completed backtest result.
    timeframe_minutes : int
        Candle timeframe in minutes.
    indent : int
        JSON indentation. Deterministic for a fixed indent.

    Returns
    -------
    str
        Strict JSON string (``allow_nan=False``). Undefined metrics are
        serialized as ``null``. No ``generated_at`` timestamp is included.
    """
    report = build_backtest_report(result, timeframe_minutes=timeframe_minutes)
    return json.dumps(report, indent=indent, allow_nan=False, sort_keys=False)


__all__: list[str] = [
    "PerformanceMetrics",
    "calculate_performance",
    "build_backtest_report",
    "export_backtest_report_json",
]
