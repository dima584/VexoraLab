// API types matching the backend schemas
// These mirror the Pydantic models in src/vexora/api/schemas.py

export interface HealthResponse {
  status: string;
  version: string;
}

export interface LatestRunSummary {
  run_id: string;
  run_type: string;
  symbol: string;
  strategy_name: string;
  total_net_pnl: number | null;
  total_return_pct: number | null;
  created_at_utc: string;
}

export interface OverviewResponse {
  run_count: number;
  ohlcv_dataset_count: number;
  funding_dataset_count: number;
  latest_run: LatestRunSummary | null;
  latest_run_timestamp: string | null;
  selected_metrics: Record<string, number | null>;
  recent_runs: LatestRunSummary[];
}

export interface DatasetSummary {
  dataset_id: string;
  symbol: string;
  exchange: string;
  data_type: string;
  tf_minutes: number | null;
  row_count: number;
  first_timestamp_utc: string;
  last_timestamp_utc: string;
  created_utc: string;
}

export interface DatasetListResponse {
  datasets: DatasetSummary[];
}

export interface RunSummary {
  run_id: string;
  run_type: string;
  symbol: string;
  strategy_name: string;
  strategy_parameters: Record<string, unknown>;
  total_net_pnl: number | null;
  total_return_pct: number | null;
  max_drawdown: number | null;
  sharpe_ratio: number | null;
  closed_trades: number | null;
  created_at_utc: string;
}

export interface RunListResponse {
  runs: RunSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface TradeSummary {
  entry_timestamp_utc: string;
  exit_timestamp_utc: string;
  side: string;
  entry_price: number;
  exit_price: number;
  quantity: number;
  gross_pnl: number;
  net_pnl: number;
  total_fees: number;
  funding_pnl: number;
  exit_reason: string;
}

export interface EquityPoint {
  timestamp_utc: string;
  equity: number;
  wallet_balance: number;
  unrealized_pnl: number;
  realized_pnl: number;
}

export interface OpenPositionSummary {
  side: string;
  entry_price: number;
  quantity: number;
  entry_timestamp_utc: string;
  mark_price: number;
  mark_timestamp_utc: string;
  unrealized_pnl: number;
  funding_pnl: number;
  funding_payments_count: number;
}

export interface RunDetailResponse {
  run_id: string;
  run_type: string;
  created_at_utc: string;
  symbol: string;
  timeframe_minutes: number;
  strategy_name: string;
  strategy_parameters: Record<string, unknown>;
  cost_config: Record<string, unknown>;
  portfolio_config: Record<string, unknown>;
  funding_dataset_id: string | null;
  funding_timing_policy: string | null;

  initial_balance: number;
  final_equity: number;
  total_net_pnl: number;
  realized_net_pnl: number | null;
  total_fees: number;
  total_funding_pnl: number;
  funding_payments_count: number;
  closed_trades: number;
  win_rate: number | null;
  profit_factor: number | null;
  expectancy: number | null;
  max_drawdown_absolute: number;
  max_drawdown_pct: number | null;
  sharpe_ratio: number | null;
  sortino_ratio: number | null;

  num_folds: number | null;
  profitable_folds: number | null;
  losing_folds: number | null;
  average_fold_return: number | null;
  median_fold_return: number | null;
  sum_fold_pnl: number | null;

  open_position: OpenPositionSummary | null;
  trades: TradeSummary[];
  equity_curve: EquityPoint[];

  report_path: string | null;
  report_sha256: string;
  report_schema_version: string;
}

export interface ComparisonRequest {
  run_ids: string[];
}

export type Comparability =
  | 'comparable'
  | 'conditional'
  | 'not_comparable';

export interface MetricComparabilityEntry {
  key: string;
  label: string;
  comparability: Comparability;
  reason: string | null;
}

export interface ConfigDifference {
  dimension: string;
  label: string;
  values: string[];
}

export interface RunComparisonRow {
  run_id: string;
  run_type: string;
  symbol: string;
  strategy_name: string;
  strategy_parameters: Record<string, unknown>;
  initial_balance: number;
  final_equity: number;
  total_net_pnl: number | null;
  total_return_pct: number | null;
  total_fees: number;
  total_funding_pnl: number;
  closed_trades: number | null;
  win_rate: number | null;
  profit_factor: number | null;
  expectancy: number | null;
  max_drawdown: number | null;
  max_drawdown_pct: number | null;
  sharpe_ratio: number | null;
  sortino_ratio: number | null;
  num_folds: number | null;
  profitable_folds: number | null;
  losing_folds: number | null;
  sum_fold_pnl: number | null;
  cost_config: Record<string, unknown>;
  portfolio_config: Record<string, unknown>;
  funding_dataset_id: string | null;
}

export interface ComparisonResponse {
  run_ids: string[];
  compatible: boolean;
  incompatibility_notes: string[];
  runs: RunComparisonRow[];
  comparison_class: Comparability;
  metric_comparability: MetricComparabilityEntry[];
  warnings: string[];
  differences: ConfigDifference[];
  incompatibility_reasons: string[];
}

export interface BacktestRequest {
  symbol: string;
  tf_minutes: number;
  dataset_id: string;
  funding_dataset_id?: string | null;
  strategy_name: string;
  quantity: number;
  stop_loss_pct: number;
  take_profit_pct: number;
  fast_window: number;
  slow_window: number;
  initial_balance: number;
  leverage: number;
  max_margin_utilization: number;
  taker_fee_rate: number;
  slippage_rate: number;
}

export interface BacktestResponse {
  run_id: string;
  status: string;
  symbol: string;
  strategy_name: string;
  summary_metrics: Record<string, unknown>;
  report_path: string | null;
  message: string;
}

export interface WalkForwardRequest {
  symbol: string;
  tf_minutes: number;
  dataset_id: string;
  funding_dataset_id?: string | null;
  quantity: number;
  stop_loss_pct: number;
  take_profit_pct: number;
  fast_window: number;
  slow_window: number;
  lookback_days: number;
  test_days: number;
  step_days: number;
  initial_balance: number;
  leverage: number;
  max_margin_utilization: number;
  taker_fee_rate: number;
  slippage_rate: number;
}

export interface WalkForwardResponse {
  run_id: string;
  status: string;
  symbol: string;
  strategy_name: string;
  num_folds: number;
  summary_metrics: Record<string, unknown>;
  report_path: string | null;
  message: string;
}
