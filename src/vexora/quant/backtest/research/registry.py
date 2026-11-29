"""Experiment Registry for backtest and walk-forward research runs.

Phase 1.0 — Task 1.10: Experiment Registry & Research Comparison.

Provides a persistent, DuckDB-backed registry for recording, retrieving,
listing, and comparing research experiments. Each run record is immutable
once written; the registry supports transactional writes, no-clobber
inserts, and deterministic ordering.

Registry database: ``data/registry/research_runs.duckdb``

This module is independent of the DatasetCatalog (which tracks OHLCV and
funding datasets) and does not modify catalog responsibilities.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import uuid
from dataclasses import dataclass

import duckdb

from vexora.data.errors import CatalogError
from vexora.data.timestamps import ensure_utc, utc_now

_REGISTRY_SCHEMA_VERSION = 1

_REGISTRY_SQL = """
CREATE TABLE IF NOT EXISTS research_runs (
    run_id                VARCHAR PRIMARY KEY,
    run_type              VARCHAR NOT NULL,
    created_at_utc        TIMESTAMP NOT NULL,
    schema_version        INTEGER NOT NULL,
    code_revision         VARCHAR,
    working_tree_dirty    BOOLEAN NOT NULL,
    ohlcv_dataset_id      VARCHAR NOT NULL,
    funding_dataset_id    VARCHAR,
    symbol                VARCHAR NOT NULL,
    timeframe_minutes     INTEGER NOT NULL,
    strategy_name         VARCHAR NOT NULL,
    strategy_parameters   JSON NOT NULL,
    cost_config           JSON NOT NULL,
    portfolio_config      JSON NOT NULL,
    funding_timing_policy VARCHAR NOT NULL,
    initial_balance       DOUBLE NOT NULL,
    final_equity          DOUBLE NOT NULL,
    total_net_pnl         DOUBLE NOT NULL,
    realized_net_pnl      DOUBLE,
    return_pct            DOUBLE,
    total_fees            DOUBLE NOT NULL,
    funding_pnl           DOUBLE NOT NULL,
    closed_trades         INTEGER NOT NULL,
    win_rate              DOUBLE,
    profit_factor         DOUBLE,
    expectancy            DOUBLE,
    max_drawdown          DOUBLE NOT NULL,
    sharpe_ratio          DOUBLE,
    sortino_ratio         DOUBLE,
    num_folds             INTEGER,
    profitable_folds      INTEGER,
    losing_folds          INTEGER,
    avg_fold_return       DOUBLE,
    median_fold_return    DOUBLE,
    sum_fold_pnl          DOUBLE,
    fold_summaries        JSON,
    report_path           VARCHAR NOT NULL,
    report_sha256         VARCHAR NOT NULL,
    report_schema_version VARCHAR NOT NULL
);
"""

_REGISTRY_META_SQL = """
CREATE TABLE IF NOT EXISTS registry_meta (
    key          VARCHAR PRIMARY KEY,
    value        VARCHAR NOT NULL,
    updated_utc  TIMESTAMP NOT NULL
);
"""


class RegistryError(Exception):
    """Base exception for all experiment registry errors."""


class DuplicateRunError(RegistryError):
    """Raised when a run_id already exists in the registry."""


class InvalidRunError(RegistryError):
    """Raised when a run record is invalid or incomplete."""


class RunNotFoundError(RegistryError):
    """Raised when a run_id is not found in the registry."""


class InvalidReportPathError(RegistryError):
    """Raised when the report file path does not exist or is unreadable."""


class IncompatibleRunError(RegistryError):
    """Raised when comparing runs with incompatible configurations."""


@dataclass(frozen=True)
class ResearchRunRecord:
    """Immutable record of a completed research run.

    Parameters
    ----------
    run_id : str
        UUID v4 identifier for the run.
    run_type : str
        ``backtest`` or ``walk_forward``.
    created_at_utc : datetime.datetime
        UTC-aware timestamp when the run was registered.
    schema_version : int
        Registry schema version at registration time.
    code_revision : str | None
        Git commit SHA, if determinable.
    working_tree_dirty : bool
        Whether the working tree had uncommitted changes.
    ohlcv_dataset_id : str
        Registered OHLCV dataset identifier.
    funding_dataset_id : str | None
        Registered funding dataset identifier, if any.
    symbol : str
        Canonical Vexora symbol (e.g. ``BTC/USDT:USDT``).
    timeframe_minutes : int
        Candle timeframe in minutes.
    strategy_name : str
        Strategy name (e.g. ``SMA Crossover``).
    strategy_parameters : dict
        Complete strategy parameter snapshot.
    cost_config : dict
        Trading cost configuration ({taker_fee_rate, slippage_rate}).
    portfolio_config : dict
        Portfolio configuration ({initial_balance, leverage,
        max_margin_utilization}).
    funding_timing_policy : str
        Description of the funding timestamp matching policy.
    initial_balance : float
        Starting wallet balance.
    final_equity : float
        Final equity at end of run.
    total_net_pnl : float
        final_equity - initial_balance.
    realized_net_pnl : float | None
        Sum of closed trade net PnL, if available.
    return_pct : float | None
        total_net_pnl / initial_balance * 100, if initial_balance > 0.
    total_fees : float
        Cumulative trading fees.
    funding_pnl : float
        Cumulative funding PnL.
    closed_trades : int
        Number of closed trades.
    win_rate : float | None
        Winning closed trades / closed trades, if any trades.
    profit_factor : float | None
        Sum of winning PnL / abs(sum of losing PnL), if any losing trades.
    expectancy : float | None
        Mean trade net PnL, if any trades.
    max_drawdown : float
        Peak-to-trough drawdown absolute.
    sharpe_ratio : float | None
        Sharpe ratio, if defined.
    sortino_ratio : float | None
        Sortino ratio, if defined.
    num_folds : int | None
        Number of walk-forward folds, if walk_forward.
    profitable_folds : int | None
        Number of folds with positive net PnL.
    losing_folds : int | None
        Number of folds with negative net PnL.
    avg_fold_return : float | None
        Mean fold return percentage.
    median_fold_return : float | None
        Median fold return percentage.
    sum_fold_pnl : float | None
        Sum of fold net PnL values.
    fold_summaries : list[dict] | None
        Per-fold summary dictionaries.
    report_path : str
        Filesystem path to the exported JSON report.
    report_sha256 : str
        SHA-256 of the exact report file bytes.
    report_schema_version : str
        Report schema version string.
    """

    run_id: str
    run_type: str
    created_at_utc: datetime.datetime
    schema_version: int
    code_revision: str | None
    working_tree_dirty: bool
    ohlcv_dataset_id: str
    funding_dataset_id: str | None
    symbol: str
    timeframe_minutes: int
    strategy_name: str
    strategy_parameters: dict
    cost_config: dict
    portfolio_config: dict
    funding_timing_policy: str
    initial_balance: float
    final_equity: float
    total_net_pnl: float
    realized_net_pnl: float | None
    return_pct: float | None
    total_fees: float
    funding_pnl: float
    closed_trades: int
    win_rate: float | None
    profit_factor: float | None
    expectancy: float | None
    max_drawdown: float
    sharpe_ratio: float | None
    sortino_ratio: float | None
    num_folds: int | None
    profitable_folds: int | None
    losing_folds: int | None
    avg_fold_return: float | None
    median_fold_return: float | None
    sum_fold_pnl: float | None
    fold_summaries: list[dict] | None
    report_path: str
    report_sha256: str
    report_schema_version: str


@dataclass(frozen=True)
class ExperimentComparison:
    """Side-by-side comparison of two or more research runs.

    Parameters
    ----------
    run_ids : tuple[str, ...]
        Ordered tuple of compared run IDs.
    runs : tuple[ResearchRunRecord, ...]
        The compared run records, in the same order as run_ids.
    compatible : bool
        Whether all runs share the same symbol, timeframe, OHLCV dataset,
        and strategy configuration.
    incompatibility_notes : tuple[str, ...]
        Human-readable descriptions of configuration differences, empty if
        compatible.
    side_by_side : dict[str, list]
        Column-oriented comparison: each key is a metric name, each value
        is a list of values (or None) aligned with run_ids order.
    """

    run_ids: tuple[str, ...]
    runs: tuple[ResearchRunRecord, ...]
    compatible: bool
    incompatibility_notes: tuple[str, ...]
    side_by_side: dict[str, list]


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent.parent.parent


def _registry_db_path() -> pathlib.Path:
    return _repo_root() / "data" / "registry" / "research_runs.duckdb"


def _compute_report_sha256(report_path: pathlib.Path) -> str:
    """Compute SHA-256 of the exact report file bytes."""
    h = hashlib.sha256()
    with open(report_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _iso_utc(dt: datetime.datetime) -> str:
    """Format a datetime as ISO-8601 with UTC offset."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc).isoformat()


def _json_default(obj):
    if isinstance(obj, datetime.datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


class ResearchRunRegistry:
    """DuckDB-backed registry for research run records.

    Parameters
    ----------
    db_path : pathlib.Path | str | None
        Path to the DuckDB registry database. Defaults to
        ``data/registry/research_runs.duckdb``.
    """

    def __init__(self, db_path: pathlib.Path | str | None = None) -> None:
        if db_path is None:
            db_path = _registry_db_path()
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._con: duckdb.DuckDBPyConnection | None = None

    @property
    def con(self) -> duckdb.DuckDBPyConnection:
        if self._con is None:
            self._con = duckdb.connect(str(self.db_path))
            self._con.execute("SET TimeZone='UTC'")
            self._init_schema()
        return self._con

    def _init_schema(self) -> None:
        """Initialize the registry schema if not already present."""
        self.con.execute(_REGISTRY_SQL)
        self.con.execute(_REGISTRY_META_SQL)
        # Record schema version
        row = self.con.execute(
            "SELECT value FROM registry_meta WHERE key = ?",
            ["schema_version"],
        ).fetchone()
        if row is None:
            self.con.execute(
                """
                INSERT INTO registry_meta (key, value, updated_utc)
                VALUES (?, ?, ?)
                """,
                ["schema_version", str(_REGISTRY_SCHEMA_VERSION),
                 _iso_utc(utc_now())],
            )

    def close(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None

    def __enter__(self) -> "ResearchRunRegistry":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register_backtest_run(
        self,
        *,
        result: object,  # ResearchResult or ResearchRunRecord
        report_path: pathlib.Path | str,
        code_revision: str | None = None,
        working_tree_dirty: bool | None = None,
    ) -> ResearchRunRecord:
        """Register a completed backtest research run.

        Parameters
        ----------
        result : ResearchResult or ResearchRunRecord
            Completed backtest research result, or a pre-built
            ResearchRunRecord (for testing).
        report_path : pathlib.Path | str
            Path to the exported JSON report file.
        code_revision : str | None
            Git commit SHA, if determinable.
        working_tree_dirty : bool | None
            Whether the working tree had uncommitted changes. If None,
            attempts to determine from git; defaults to False.

        Returns
        -------
        ResearchRunRecord
            The registered run record.

        Raises
        ------
        DuplicateRunError
            If a run with the same run_id already exists.
        InvalidReportPathError
            If the report file does not exist or is unreadable.
        InvalidRunError
            If the result is missing required fields.
        """
        from .runner import ResearchResult

        if isinstance(result, ResearchRunRecord):
            # Direct registration from a pre-built record (testing convenience)
            record = result
            report_path = pathlib.Path(report_path)
            if not report_path.is_file():
                raise InvalidReportPathError(
                    f"Report file not found: {report_path}"
                )
            report_sha256 = _compute_report_sha256(report_path)
            record = record.__class__(
                **{**record.__dict__, "report_path": str(report_path),
                   "report_sha256": report_sha256}
            )
            # Check for duplicate run_id
            existing = self.con.execute(
                "SELECT run_id FROM research_runs WHERE run_id = ?",
                [record.run_id]
            ).fetchone()
            if existing is not None:
                raise DuplicateRunError(
                    f"Run {record.run_id} is already registered in the "
                    "registry."
                )
            self._insert_record(record)
            return record

        if not isinstance(result, ResearchResult):
            raise InvalidRunError(
                "result must be a ResearchResult or ResearchRunRecord instance"
            )

        report_path = pathlib.Path(report_path)
        if not report_path.is_file():
            raise InvalidReportPathError(
                f"Report file not found: {report_path}"
            )

        report_sha256 = _compute_report_sha256(report_path)
        run_id = str(uuid.uuid4())
        created_at = utc_now()

        # Check for duplicate run_id
        existing = self.con.execute(
            "SELECT run_id FROM research_runs WHERE run_id = ?", [run_id]
        ).fetchone()
        if existing is not None:
            raise DuplicateRunError(
                f"Run {run_id} is already registered in the registry."
            )

        metrics = result.performance_metrics
        strategy_params_json = json.dumps(
            result.strategy_parameters, sort_keys=True, default=_json_default
        )
        cost_config_json = json.dumps(
            result.cost_config, sort_keys=True, default=_json_default
        )
        portfolio_config_json = json.dumps(
            result.portfolio_config, sort_keys=True, default=_json_default
        )
        fold_summaries_json = None
        fold_summaries = getattr(result.report, "get", lambda *a, **k: {})(
            "folds"
        )
        if fold_summaries:
            fold_summaries_json = json.dumps(
                fold_summaries, sort_keys=True, default=_json_default
            )

        timing_policy_val = result.report.get("timing_policy", "")
        timing_policy_str = (
            timing_policy_val if isinstance(timing_policy_val, str)
            else str(timing_policy_val)
        )

        record = ResearchRunRecord(
            run_id=run_id,
            run_type="backtest",
            created_at_utc=created_at,
            schema_version=_REGISTRY_SCHEMA_VERSION,
            code_revision=code_revision,
            working_tree_dirty=bool(working_tree_dirty) if working_tree_dirty is not None else False,
            ohlcv_dataset_id=result.dataset_id,
            funding_dataset_id=result.funding_dataset_id,
            symbol=result.symbol,
            timeframe_minutes=result.tf_minutes,
            strategy_name=result.strategy_name,
            strategy_parameters=result.strategy_parameters,
            cost_config=result.cost_config,
            portfolio_config=result.portfolio_config,
            funding_timing_policy=timing_policy_str,
            initial_balance=result.backtest_result.final_wallet_balance
            - result.performance_metrics.total_net_pnl,
            final_equity=result.backtest_result.final_equity,
            total_net_pnl=result.performance_metrics.total_net_pnl,
            realized_net_pnl=result.performance_metrics.realized_net_pnl,
            return_pct=result.performance_metrics.total_return_pct,
            total_fees=result.backtest_result.total_fees,
            funding_pnl=result.backtest_result.total_funding_pnl,
            closed_trades=result.backtest_result.trade_count,
            win_rate=result.performance_metrics.win_rate,
            profit_factor=result.performance_metrics.profit_factor,
            expectancy=result.performance_metrics.expectancy,
            max_drawdown=result.backtest_result.final_equity
            - max(
                s.equity for s in result.backtest_result.equity_curve
            ) if result.backtest_result.equity_curve else 0.0,
            sharpe_ratio=result.performance_metrics.sharpe_ratio,
            sortino_ratio=result.performance_metrics.sortino_ratio,
            num_folds=None,
            profitable_folds=None,
            losing_folds=None,
            avg_fold_return=None,
            median_fold_return=None,
            sum_fold_pnl=None,
            fold_summaries=None,
            report_path=str(report_path),
            report_sha256=report_sha256,
            report_schema_version=result.report.get(
                "schema_version", "vexora.backtest.report.v1"
            ),
        )

        self._insert_record(record)
        return record

    def register_walk_forward_run(
        self,
        *,
        result: object,  # WalkForwardResult or ResearchRunRecord
        report_path: pathlib.Path | str,
        code_revision: str | None = None,
        working_tree_dirty: bool | None = None,
    ) -> ResearchRunRecord:
        """Register a completed walk-forward research run.

        Parameters
        ----------
        result : WalkForwardResult or ResearchRunRecord
            Completed walk-forward research result, or a pre-built
            ResearchRunRecord (for testing).
        report_path : pathlib.Path | str
            Path to the exported JSON report file.
        code_revision : str | None
            Git commit SHA, if determinable.
        working_tree_dirty : bool | None
            Whether the working tree had uncommitted changes.

        Returns
        -------
        ResearchRunRecord
            The registered run record.
        """
        from .walkforward import WalkForwardResult

        if isinstance(result, ResearchRunRecord):
            # Direct registration from a pre-built record (testing convenience)
            record = result
            report_path = pathlib.Path(report_path)
            if not report_path.is_file():
                raise InvalidReportPathError(
                    f"Report file not found: {report_path}"
                )
            report_sha256 = _compute_report_sha256(report_path)
            record = record.__class__(
                **{**record.__dict__, "report_path": str(report_path),
                   "report_sha256": report_sha256}
            )
            # Check for duplicate run_id
            existing = self.con.execute(
                "SELECT run_id FROM research_runs WHERE run_id = ?",
                [record.run_id]
            ).fetchone()
            if existing is not None:
                raise DuplicateRunError(
                    f"Run {record.run_id} is already registered in the "
                    "registry."
                )
            self._insert_record(record)
            return record

        if not isinstance(result, WalkForwardResult):
            raise InvalidRunError(
                "result must be a WalkForwardResult or ResearchRunRecord "
                "instance"
            )

        report_path = pathlib.Path(report_path)
        if not report_path.is_file():
            raise InvalidReportPathError(
                f"Report file not found: {report_path}"
            )

        report_sha256 = _compute_report_sha256(report_path)
        run_id = str(uuid.uuid4())
        created_at = utc_now()

        existing = self.con.execute(
            "SELECT run_id FROM research_runs WHERE run_id = ?", [run_id]
        ).fetchone()
        if existing is not None:
            raise DuplicateRunError(
                f"Run {run_id} is already registered in the registry."
            )

        config = result.config
        fold_summaries = []
        for f in result.folds:
            fold_summaries.append(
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

        strategy_params_json = json.dumps(
            config.strategy.parameters, sort_keys=True, default=_json_default
        )
        cost_config_json = json.dumps(
            config.cost_config, sort_keys=True, default=_json_default
        )
        portfolio_config_json = json.dumps(
            config.portfolio_config, sort_keys=True, default=_json_default
        )
        fold_summaries_json = json.dumps(
            fold_summaries, sort_keys=True, default=_json_default
        )

        record = ResearchRunRecord(
            run_id=run_id,
            run_type="walk_forward",
            created_at_utc=created_at,
            schema_version=_REGISTRY_SCHEMA_VERSION,
            code_revision=code_revision,
            working_tree_dirty=bool(working_tree_dirty) if working_tree_dirty is not None else False,
            ohlcv_dataset_id=config.dataset_id,
            funding_dataset_id=config.funding_dataset_id,
            symbol=config.symbol,
            timeframe_minutes=config.tf_minutes,
            strategy_name=config.strategy.name,
            strategy_parameters=config.strategy.parameters,
            cost_config=config.cost_config,
            portfolio_config=config.portfolio_config,
            funding_timing_policy=result.timing_policy,
            initial_balance=config.initial_balance,
            final_equity=result.folds[-1].final_equity if result.folds else config.initial_balance,
            total_net_pnl=result.sum_fold_pnl if result.sum_fold_pnl is not None else 0.0,
            realized_net_pnl=None,
            return_pct=None,
            total_fees=sum(f.total_fees for f in result.folds),
            funding_pnl=sum(f.total_funding_pnl for f in result.folds),
            closed_trades=sum(f.closed_trades for f in result.folds),
            win_rate=None,
            profit_factor=None,
            expectancy=None,
            max_drawdown=max(
                (f.max_drawdown_absolute for f in result.folds),
                default=0.0,
            ),
            sharpe_ratio=None,
            sortino_ratio=None,
            num_folds=result.num_folds,
            profitable_folds=result.profitable_folds,
            losing_folds=result.losing_folds,
            avg_fold_return=result.average_fold_return,
            median_fold_return=result.median_fold_return,
            sum_fold_pnl=result.sum_fold_pnl,
            fold_summaries=fold_summaries,
            report_path=str(report_path),
            report_sha256=report_sha256,
            report_schema_version=result.report.get(
                "schema_version", "vexora.walkforward.report.v1"
            ),
        )

        self._insert_record(record)
        return record

    def _insert_record(self, record: ResearchRunRecord) -> None:
        """Insert a ResearchRunRecord into the registry (transactional)."""
        strategy_params_json = json.dumps(
            record.strategy_parameters, sort_keys=True, default=_json_default
        )
        cost_config_json = json.dumps(
            record.cost_config, sort_keys=True, default=_json_default
        )
        portfolio_config_json = json.dumps(
            record.portfolio_config, sort_keys=True, default=_json_default
        )
        fold_summaries_json = json.dumps(
            record.fold_summaries, sort_keys=True, default=_json_default
        ) if record.fold_summaries is not None else None

        self.con.execute(
            """
            INSERT INTO research_runs (
                run_id, run_type, created_at_utc, schema_version,
                code_revision, working_tree_dirty, ohlcv_dataset_id,
                funding_dataset_id, symbol, timeframe_minutes,
                strategy_name, strategy_parameters, cost_config,
                portfolio_config, funding_timing_policy,
                initial_balance, final_equity, total_net_pnl,
                realized_net_pnl, return_pct, total_fees,
                funding_pnl, closed_trades, win_rate,
                profit_factor, expectancy, max_drawdown,
                sharpe_ratio, sortino_ratio,
                num_folds, profitable_folds, losing_folds,
                avg_fold_return, median_fold_return, sum_fold_pnl,
                fold_summaries, report_path, report_sha256,
                report_schema_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                      ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                      ?, ?)
            """,
            [
                record.run_id,
                record.run_type,
                _iso_utc(record.created_at_utc),
                record.schema_version,
                record.code_revision,
                record.working_tree_dirty,
                record.ohlcv_dataset_id,
                record.funding_dataset_id,
                record.symbol,
                record.timeframe_minutes,
                record.strategy_name,
                strategy_params_json,
                cost_config_json,
                portfolio_config_json,
                record.funding_timing_policy,
                record.initial_balance,
                record.final_equity,
                record.total_net_pnl,
                record.realized_net_pnl,
                record.return_pct,
                record.total_fees,
                record.funding_pnl,
                record.closed_trades,
                record.win_rate,
                record.profit_factor,
                record.expectancy,
                record.max_drawdown,
                record.sharpe_ratio,
                record.sortino_ratio,
                record.num_folds,
                record.profitable_folds,
                record.losing_folds,
                record.avg_fold_return,
                record.median_fold_return,
                record.sum_fold_pnl,
                fold_summaries_json,
                record.report_path,
                record.report_sha256,
                record.report_schema_version,
            ],
        )

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    def get_run(self, run_id: str) -> ResearchRunRecord:
        """Retrieve a research run record by ID.

        Parameters
        ----------
        run_id : str
            The run ID to retrieve.

        Returns
        -------
        ResearchRunRecord
            The registered run record.

        Raises
        ------
        RunNotFoundError
            If no run with the given ID exists.
        """
        row = self.con.execute(
            """
            SELECT run_id, run_type, created_at_utc, schema_version,
                   code_revision, working_tree_dirty, ohlcv_dataset_id,
                   funding_dataset_id, symbol, timeframe_minutes,
                   strategy_name, strategy_parameters, cost_config,
                   portfolio_config, funding_timing_policy,
                   initial_balance, final_equity, total_net_pnl,
                   realized_net_pnl, return_pct, total_fees,
                   funding_pnl, closed_trades, win_rate,
                   profit_factor, expectancy, max_drawdown,
                   sharpe_ratio, sortino_ratio,
                   num_folds, profitable_folds, losing_folds,
                   avg_fold_return, median_fold_return, sum_fold_pnl,
                   fold_summaries, report_path, report_sha256,
                   report_schema_version
            FROM research_runs
            WHERE run_id = ?
            """,
            [run_id],
        ).fetchone()

        if row is None:
            raise RunNotFoundError(
                f"No run with ID {run_id!r} found in the registry."
            )

        return self._row_to_record(row)

    def _row_to_record(self, row: tuple) -> ResearchRunRecord:
        """Convert a database row to a ResearchRunRecord."""
        (
            run_id, run_type, created_at_utc, schema_version,
            code_revision, working_tree_dirty, ohlcv_dataset_id,
            funding_dataset_id, symbol, timeframe_minutes,
            strategy_name, strategy_parameters_json, cost_config_json,
            portfolio_config_json, funding_timing_policy,
            initial_balance, final_equity, total_net_pnl,
            realized_net_pnl, return_pct, total_fees,
            funding_pnl, closed_trades, win_rate,
            profit_factor, expectancy, max_drawdown,
            sharpe_ratio, sortino_ratio,
            num_folds, profitable_folds, losing_folds,
            avg_fold_return, median_fold_return, sum_fold_pnl,
            fold_summaries_json, report_path, report_sha256,
            report_schema_version,
        ) = row

        import json as _json

        return ResearchRunRecord(
            run_id=run_id,
            run_type=run_type,
            created_at_utc=self._restore_utc(created_at_utc),
            schema_version=schema_version,
            code_revision=code_revision,
            working_tree_dirty=bool(working_tree_dirty),
            ohlcv_dataset_id=ohlcv_dataset_id,
            funding_dataset_id=funding_dataset_id,
            symbol=symbol,
            timeframe_minutes=timeframe_minutes,
            strategy_name=strategy_name,
            strategy_parameters=_json.loads(strategy_parameters_json),
            cost_config=_json.loads(cost_config_json),
            portfolio_config=_json.loads(portfolio_config_json),
            funding_timing_policy=funding_timing_policy,
            initial_balance=initial_balance,
            final_equity=final_equity,
            total_net_pnl=total_net_pnl,
            realized_net_pnl=realized_net_pnl,
            return_pct=return_pct,
            total_fees=total_fees,
            funding_pnl=funding_pnl,
            closed_trades=closed_trades,
            win_rate=win_rate,
            profit_factor=profit_factor,
            expectancy=expectancy,
            max_drawdown=max_drawdown,
            sharpe_ratio=sharpe_ratio,
            sortino_ratio=sortino_ratio,
            num_folds=num_folds,
            profitable_folds=profitable_folds,
            losing_folds=losing_folds,
            avg_fold_return=avg_fold_return,
            median_fold_return=median_fold_return,
            sum_fold_pnl=sum_fold_pnl,
            fold_summaries=_json.loads(fold_summaries_json)
            if fold_summaries_json is not None else None,
            report_path=report_path,
            report_sha256=report_sha256,
            report_schema_version=report_schema_version,
        )

    @staticmethod
    def _restore_utc(dt) -> datetime.datetime:
        """Restore UTC timezone info from a DuckDB timestamp."""
        if dt is None:
            return None
        return ensure_utc(dt)

    # ------------------------------------------------------------------
    # Listing and filtering
    # ------------------------------------------------------------------

    def list_runs(
        self,
        *,
        run_type: str | None = None,
        symbol: str | None = None,
        timeframe_minutes: int | None = None,
        strategy_name: str | None = None,
        ohlcv_dataset_id: str | None = None,
        funding_dataset_id: str | None = None,
        created_after: datetime.datetime | None = None,
        created_before: datetime.datetime | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[ResearchRunRecord]:
        """List research runs with optional filtering.

        Results are returned in chronological order (oldest first).

        Parameters
        ----------
        run_type : str | None
            Filter by run type ('backtest' or 'walk_forward').
        symbol : str | None
            Filter by symbol.
        timeframe_minutes : int | None
            Filter by timeframe in minutes.
        strategy_name : str | None
            Filter by strategy name (exact match).
        ohlcv_dataset_id : str | None
            Filter by OHLCV dataset ID.
        funding_dataset_id : str | None
            Filter by funding dataset ID.
        created_after : datetime.datetime | None
            Filter runs created after this timestamp (inclusive).
        created_before : datetime.datetime | None
            Filter runs created before this timestamp (exclusive).
        limit : int | None
            Maximum number of results to return.
        offset : int
            Number of results to skip (for pagination).

        Returns
        -------
        list[ResearchRunRecord]
            Matching run records in chronological order.
        """
        conditions: list[str] = []
        params: list = []

        if run_type is not None:
            conditions.append("run_type = ?")
            params.append(run_type)
        if symbol is not None:
            conditions.append("symbol = ?")
            params.append(symbol)
        if timeframe_minutes is not None:
            conditions.append("timeframe_minutes = ?")
            params.append(timeframe_minutes)
        if strategy_name is not None:
            conditions.append("strategy_name = ?")
            params.append(strategy_name)
        if ohlcv_dataset_id is not None:
            conditions.append("ohlcv_dataset_id = ?")
            params.append(ohlcv_dataset_id)
        if funding_dataset_id is not None:
            conditions.append("funding_dataset_id = ?")
            params.append(funding_dataset_id)
        if created_after is not None:
            conditions.append("created_at_utc >= ?")
            params.append(_iso_utc(ensure_utc(created_after)))
        if created_before is not None:
            conditions.append("created_at_utc < ?")
            params.append(_iso_utc(ensure_utc(created_before)))

        where_clause = ""
        if conditions:
            where_clause = "WHERE " + " AND ".join(conditions)

        sql = f"""
            SELECT run_id, run_type, created_at_utc, schema_version,
                   code_revision, working_tree_dirty, ohlcv_dataset_id,
                   funding_dataset_id, symbol, timeframe_minutes,
                   strategy_name, strategy_parameters, cost_config,
                   portfolio_config, funding_timing_policy,
                   initial_balance, final_equity, total_net_pnl,
                   realized_net_pnl, return_pct, total_fees,
                   funding_pnl, closed_trades, win_rate,
                   profit_factor, expectancy, max_drawdown,
                   sharpe_ratio, sortino_ratio,
                   num_folds, profitable_folds, losing_folds,
                   avg_fold_return, median_fold_return, sum_fold_pnl,
                   fold_summaries, report_path, report_sha256,
                   report_schema_version
            FROM research_runs
            {where_clause}
            ORDER BY created_at_utc ASC
        """
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        if offset:
            sql += f" OFFSET {int(offset)}"

        rows = self.con.execute(sql, params).fetchall()
        return [self._row_to_record(row) for row in rows]

    # ------------------------------------------------------------------
    # Comparison
    # ------------------------------------------------------------------

    def compare_runs(self, run_ids: tuple[str, ...]) -> ExperimentComparison:
        """Compare multiple research runs side by side.

        Parameters
        ----------
        run_ids : tuple[str, ...]
            Ordered tuple of run IDs to compare. Must contain at least 2 IDs.

        Returns
        -------
        ExperimentComparison
            Side-by-side comparison with compatibility analysis.

        Raises
        ------
        RunNotFoundError
            If any run ID is not found.
        ValueError
            If fewer than 2 run IDs are provided.
        """
        if len(run_ids) < 2:
            raise ValueError(
                "At least 2 run IDs are required for comparison."
            )

        runs = tuple(self.get_run(rid) for rid in run_ids)

        # Check compatibility
        first = runs[0]
        incompatible_fields: list[tuple[str, object, object]] = []

        # Compare symbol
        for r in runs[1:]:
            if r.symbol != first.symbol:
                incompatible_fields.append(
                    ("symbol", first.symbol, r.symbol)
                )
            if r.timeframe_minutes != first.timeframe_minutes:
                incompatible_fields.append(
                    ("timeframe_minutes", first.timeframe_minutes,
                     r.timeframe_minutes)
                )
            if r.ohlcv_dataset_id != first.ohlcv_dataset_id:
                incompatible_fields.append(
                    ("ohlcv_dataset_id", first.ohlcv_dataset_id,
                     r.ohlcv_dataset_id)
                )
            if r.strategy_name != first.strategy_name:
                incompatible_fields.append(
                    ("strategy_name", first.strategy_name,
                     r.strategy_name)
                )
            if r.strategy_parameters != first.strategy_parameters:
                incompatible_fields.append(
                    ("strategy_parameters", first.strategy_parameters,
                     r.strategy_parameters)
                )

        compatible = len(incompatible_fields) == 0

        # Build side-by-side comparison
        side_by_side: dict[str, list] = {}
        fields_to_compare = [
            ("symbol", lambda r: r.symbol),
            ("timeframe_minutes", lambda r: r.timeframe_minutes),
            ("strategy_name", lambda r: r.strategy_name),
            ("initial_balance", lambda r: r.initial_balance),
            ("leverage", lambda r: r.portfolio_config.get("leverage")),
            ("max_margin_utilization",
             lambda r: r.portfolio_config.get("max_margin_utilization")),
            ("taker_fee_rate",
             lambda r: r.cost_config.get("taker_fee_rate")),
            ("slippage_rate",
             lambda r: r.cost_config.get("slippage_rate")),
            ("total_net_pnl", lambda r: r.total_net_pnl),
            ("return_pct", lambda r: r.return_pct),
            ("realized_net_pnl", lambda r: r.realized_net_pnl),
            ("total_fees", lambda r: r.total_fees),
            ("funding_pnl", lambda r: r.funding_pnl),
            ("closed_trades", lambda r: r.closed_trades),
            ("win_rate", lambda r: r.win_rate),
            ("profit_factor", lambda r: r.profit_factor),
            ("expectancy", lambda r: r.expectancy),
            ("max_drawdown", lambda r: r.max_drawdown),
            ("sharpe_ratio", lambda r: r.sharpe_ratio),
            ("sortino_ratio", lambda r: r.sortino_ratio),
        ]

        for name, extractor in fields_to_compare:
            side_by_side[name] = [extractor(r) for r in runs]

        # Add walk-forward specific fields if any run is walk_forward
        if any(r.run_type == "walk_forward" for r in runs):
            side_by_side["run_type"] = [r.run_type for r in runs]
            side_by_side["num_folds"] = [r.num_folds for r in runs]
            side_by_side["profitable_folds"] = [r.profitable_folds for r in runs]
            side_by_side["losing_folds"] = [r.losing_folds for r in runs]
            side_by_side["sum_fold_pnl"] = [r.sum_fold_pnl for r in runs]
            side_by_side["avg_fold_return"] = [r.avg_fold_return for r in runs]
            side_by_side["median_fold_return"] = [r.median_fold_return for r in runs]

        incompatibility_notes = tuple(
            f"{field}: {a!r} vs {b!r}" for field, a, b in incompatible_fields
        )

        return ExperimentComparison(
            run_ids=run_ids,
            runs=runs,
            compatible=compatible,
            incompatibility_notes=incompatibility_notes,
            side_by_side=side_by_side,
        )


__all__: list[str] = [
    "ResearchRunRegistry",
    "ResearchRunRecord",
    "ExperimentComparison",
    "RegistryError",
    "DuplicateRunError",
    "InvalidRunError",
    "RunNotFoundError",
    "InvalidReportPathError",
    "IncompatibleRunError",
    "register_backtest_run",
    "register_walk_forward_run",
    "get_run",
    "list_runs",
    "compare_runs",
]


def register_backtest_run(
    *,
    result: object,
    report_path: pathlib.Path | str,
    code_revision: str | None = None,
    working_tree_dirty: bool | None = None,
    registry: ResearchRunRegistry | None = None,
) -> ResearchRunRecord:
    """Convenience function to register a backtest run.

    Parameters
    ----------
    result : ResearchResult
        Completed backtest research result.
    report_path : pathlib.Path | str
        Path to the exported JSON report file.
    code_revision : str | None
        Git commit SHA, if determinable.
    working_tree_dirty : bool | None
        Whether the working tree had uncommitted changes.
    registry : ResearchRunRegistry | None
        Registry instance. Defaults to a new registry at the standard path.

    Returns
    -------
    ResearchRunRecord
        The registered run record.
    """
    reg = registry or ResearchRunRegistry()
    try:
        return reg.register_backtest_run(
            result=result,
            report_path=report_path,
            code_revision=code_revision,
            working_tree_dirty=working_tree_dirty,
        )
    finally:
        if registry is None:
            reg.close()


def register_walk_forward_run(
    *,
    result: object,
    report_path: pathlib.Path | str,
    code_revision: str | None = None,
    working_tree_dirty: bool | None = None,
    registry: ResearchRunRegistry | None = None,
) -> ResearchRunRecord:
    """Convenience function to register a walk-forward run.

    Parameters
    ----------
    result : WalkForwardResult
        Completed walk-forward research result.
    report_path : pathlib.Path | str
        Path to the exported JSON report file.
    code_revision : str | None
        Git commit SHA, if determinable.
    working_tree_dirty : bool | None
        Whether the working tree had uncommitted changes.
    registry : ResearchRunRegistry | None
        Registry instance. Defaults to a new registry at the standard path.

    Returns
    -------
    ResearchRunRecord
        The registered run record.
    """
    reg = registry or ResearchRunRegistry()
    try:
        return reg.register_walk_forward_run(
            result=result,
            report_path=report_path,
            code_revision=code_revision,
            working_tree_dirty=working_tree_dirty,
        )
    finally:
        if registry is None:
            reg.close()


def get_run(run_id: str, registry: ResearchRunRegistry | None = None) -> ResearchRunRecord:
    """Retrieve a research run record by ID.

    Parameters
    ----------
    run_id : str
        The run ID to retrieve.
    registry : ResearchRunRegistry | None
        Registry instance. Defaults to a new registry at the standard path.

    Returns
    -------
    ResearchRunRecord
        The registered run record.

    Raises
    ------
    RunNotFoundError
        If no run with the given ID exists.
    """
    reg = registry or ResearchRunRegistry()
    try:
        return reg.get_run(run_id)
    finally:
        if registry is None:
            reg.close()


def list_runs(
    *,
    run_type: str | None = None,
    symbol: str | None = None,
    timeframe_minutes: int | None = None,
    strategy_name: str | None = None,
    ohlcv_dataset_id: str | None = None,
    funding_dataset_id: str | None = None,
    created_after: datetime.datetime | None = None,
    created_before: datetime.datetime | None = None,
    limit: int | None = None,
    offset: int = 0,
    registry: ResearchRunRegistry | None = None,
) -> list[ResearchRunRecord]:
    """List research runs with optional filtering.

    Parameters
    ----------
    run_type : str | None
        Filter by run type ('backtest' or 'walk_forward').
    symbol : str | None
        Filter by symbol.
    timeframe_minutes : int | None
        Filter by timeframe in minutes.
    strategy_name : str | None
        Filter by strategy name (exact match).
    ohlcv_dataset_id : str | None
        Filter by OHLCV dataset ID.
    funding_dataset_id : str | None
        Filter by funding dataset ID.
    created_after : datetime.datetime | None
        Filter runs created after this timestamp (inclusive).
    created_before : datetime.datetime | None
        Filter runs created before this timestamp (exclusive).
    limit : int | None
        Maximum number of results to return.
    offset : int
        Number of results to skip (for pagination).
    registry : ResearchRunRegistry | None
        Registry instance. Defaults to a new registry at the standard path.

    Returns
    -------
    list[ResearchRunRecord]
        Matching run records in chronological order.
    """
    reg = registry or ResearchRunRegistry()
    try:
        return reg.list_runs(
            run_type=run_type,
            symbol=symbol,
            timeframe_minutes=timeframe_minutes,
            strategy_name=strategy_name,
            ohlcv_dataset_id=ohlcv_dataset_id,
            funding_dataset_id=funding_dataset_id,
            created_after=created_after,
            created_before=created_before,
            limit=limit,
            offset=offset,
        )
    finally:
        if registry is None:
            reg.close()


def compare_runs(
    run_ids: tuple[str, ...],
    registry: ResearchRunRegistry | None = None,
) -> ExperimentComparison:
    """Compare multiple research runs side by side.

    Parameters
    ----------
    run_ids : tuple[str, ...]
        Ordered tuple of run IDs to compare. Must contain at least 2 IDs.
    registry : ResearchRunRegistry | None
        Registry instance. Defaults to a new registry at the standard path.

    Returns
    -------
    ExperimentComparison
        Side-by-side comparison with compatibility analysis.

    Raises
    ------
    RunNotFoundError
        If any run ID is not found.
    ValueError
        If fewer than 2 run IDs are provided.
    """
    reg = registry or ResearchRunRegistry()
    try:
        return reg.compare_runs(run_ids)
    finally:
        if registry is None:
            reg.close()
