import { useEffect, useMemo, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { EmptyState } from '@/components/ui/EmptyState';
import { apiClient } from '@/lib/api';
import { RunDetailResponse } from '@/api/types';
import {
  cn,
  formatCurrency,
  formatNumber,
  formatTimestamp,
  pnlColor,
} from '@/lib/utils';
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  Cell,
} from 'recharts';

interface RunDetailContentProps {
  run: RunDetailResponse;
}

function RunDetailContent({ run }: RunDetailContentProps) {
  const totalReturnPct = useMemo(() => {
    if (!run.initial_balance) return null;
    return (run.total_net_pnl / run.initial_balance) * 100;
  }, [run.initial_balance, run.total_net_pnl]);

  const drawdownData = useMemo(() => {
    if (!run.equity_curve.length) return [];
    let peak = -Infinity;
    return run.equity_curve.map((point) => {
      const equity = point.equity;
      if (equity > peak) peak = equity;
      const drawdown = peak > 0 ? ((equity - peak) / peak) * 100 : 0;
      return {
        timestamp_utc: point.timestamp_utc,
        drawdown: Math.min(drawdown, 0),
        equity,
        peak,
      };
    });
  }, [run.equity_curve]);

  const maxDrawdownPoint = useMemo(() => {
    if (!drawdownData.length) return null;
    return drawdownData.reduce((min, point) =>
      point.drawdown < min.drawdown ? point : min
    );
  }, [drawdownData]);

  const winningTrades = run.trades.filter((t) => t.net_pnl > 0);
  const losingTrades = run.trades.filter((t) => t.net_pnl < 0);
  const avgWin = winningTrades.length
    ? winningTrades.reduce((sum, t) => sum + t.net_pnl, 0) / winningTrades.length
    : 0;
  const avgLoss = losingTrades.length
    ? losingTrades.reduce((sum, t) => sum + t.net_pnl, 0) / losingTrades.length
    : 0;

  const pnlDistribution = useMemo(() => {
    if (!run.trades.length) return [];
    const bins = 10;
    const pnls = run.trades.map((t) => t.net_pnl);
    const min = Math.min(...pnls);
    const max = Math.max(...pnls);
    if (min === max) return [{ range: `${min.toFixed(2)}`, count: pnls.length }];
    const binSize = (max - min) / bins;
    const distribution = Array.from({ length: bins }, (_, i) => {
      const binMin = min + i * binSize;
      const binMax = binMin + binSize;
      const count = pnls.filter(
        (p) => p >= binMin && (i === bins - 1 ? p <= binMax : p < binMax)
      ).length;
      return {
        range: `${binMin.toFixed(2)} to ${binMax.toFixed(2)}`,
        count,
      };
    });
    return distribution.filter((b) => b.count > 0);
  }, [run.trades]);

  const chartTooltipFormatter = (value: number, name: string) => {
    if (name === 'equity' || name === 'wallet_balance' || name === 'peak') {
      return [formatCurrency(value), name];
    }
    if (name === 'drawdown') {
      return [`${value.toFixed(2)}%`, name];
    }
    return [formatNumber(value), name];
  };

  const tooltipDateFormatter = (iso: string) => {
    try {
      return new Date(iso).toLocaleString();
    } catch {
      return iso;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Run Details</h1>
          <p className="text-sm text-slate-400 mt-1">
            {run.run_type === 'walk_forward'
              ? 'Walk-Forward Validation'
              : 'Historical Backtest'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="secondary">{run.run_type}</Badge>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Total Net PnL"
          value={run.total_net_pnl}
          subtitle="Net profit/loss"
        />
        <MetricCard
          title="Total Return"
          value={totalReturnPct}
          subtitle="Return percentage"
          isPercent
        />
        <MetricCard
          title="Final Equity"
          value={run.final_equity}
          subtitle="Ending equity"
        />
        <MetricCard
          title="Max Drawdown"
          value={run.max_drawdown_absolute}
          subtitle="Absolute drawdown"
          isNegativeMetric
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Win Rate"
          value={run.win_rate !== null ? run.win_rate * 100 : null}
          subtitle="Win rate %"
          isPercent
        />
        <MetricCard
          title="Profit Factor"
          value={run.profit_factor}
          subtitle="Gross profit / gross loss"
        />
        <MetricCard
          title="Sharpe Ratio"
          value={run.sharpe_ratio}
          subtitle="Risk-adjusted return"
        />
        <MetricCard
          title="Sortino Ratio"
          value={run.sortino_ratio}
          subtitle="Downside risk-adjusted"
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Closed Trades"
          value={run.closed_trades}
          subtitle="Completed trades"
        />
        <MetricCard
          title="Winning Trades"
          value={winningTrades.length}
          subtitle="Profitable trades"
        />
        <MetricCard
          title="Losing Trades"
          value={losingTrades.length}
          subtitle="Unprofitable trades"
        />
        <MetricCard
          title="Expectancy"
          value={run.expectancy}
          subtitle="Expected value per trade"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Equity Curve</CardTitle>
          </CardHeader>
          <CardContent>
            {run.equity_curve.length === 0 ? (
              <EmptyState
                title="No equity curve data"
                description="Equity curve data is not available for this run."
              />
            ) : (
              <div className="h-80">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={run.equity_curve} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                    <XAxis
                      dataKey="timestamp_utc"
                      tickFormatter={tooltipDateFormatter}
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
                      axisLine={{ stroke: '#374151' }}
                      tickLine={{ stroke: '#374151' }}
                      interval="preserveStartEnd"
                    />
                    <YAxis
                      tickFormatter={(value) => formatCurrency(value)}
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
                      axisLine={{ stroke: '#374151' }}
                      tickLine={{ stroke: '#374151' }}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#1e293b',
                        border: '1px solid #334155',
                        borderRadius: '8px',
                        boxShadow: '0 4px 6px -1px rgba(0,0,0,0.1)',
                      }}
                      labelFormatter={tooltipDateFormatter}
                      formatter={chartTooltipFormatter}
                    />
                    <Legend
                      wrapperStyle={{ paddingTop: '8px' }}
                      iconType="circle"
                      iconSize={8}
                    />
                    <Area
                      type="monotone"
                      dataKey="equity"
                      stroke="#10b981"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#equityGradient)"
                      name="Equity"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Drawdown</CardTitle>
          </CardHeader>
          <CardContent>
            {drawdownData.length === 0 ? (
              <EmptyState
                title="No drawdown data"
                description="Drawdown cannot be calculated without equity curve."
              />
            ) : (
              <div className="h-80">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={drawdownData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="drawdownGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#f43f5e" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#f43f5e" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                    <XAxis
                      dataKey="timestamp_utc"
                      tickFormatter={tooltipDateFormatter}
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
                      axisLine={{ stroke: '#374151' }}
                      tickLine={{ stroke: '#374151' }}
                      interval="preserveStartEnd"
                    />
                    <YAxis
                      tickFormatter={(value) => `${value.toFixed(1)}%`}
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
                      axisLine={{ stroke: '#374151' }}
                      tickLine={{ stroke: '#374151' }}
                      domain={['dataMin', 0]}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#1e293b',
                        border: '1px solid #334155',
                        borderRadius: '8px',
                        boxShadow: '0 4px 6px -1px rgba(0,0,0,0.1)',
                      }}
                      labelFormatter={tooltipDateFormatter}
                      formatter={(value: number) => [`${value.toFixed(2)}%`, 'Drawdown']}
                    />
                    <Area
                      type="monotone"
                      dataKey="drawdown"
                      stroke="#f43f5e"
                      strokeWidth={1.5}
                      fillOpacity={1}
                      fill="url(#drawdownGradient)"
                      name="Drawdown"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
            {maxDrawdownPoint && (
              <p className="mt-3 text-xs text-slate-500">
                Max drawdown: <span className="text-rose-400 font-mono">{maxDrawdownPoint.drawdown.toFixed(2)}%</span>{' '}
                at <span className="font-mono">{tooltipDateFormatter(maxDrawdownPoint.timestamp_utc)}</span>
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Trade Analytics</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {run.trades.length === 0 ? (
              <EmptyState
                title="No trades"
                description="No closed trades available for this run."
              />
            ) : (
              <>
                <div className="grid grid-cols-2 gap-4">
                  <StatItem label="Total Trades" value={run.closed_trades} />
                  <StatItem label="Winning Trades" value={winningTrades.length} positive />
                  <StatItem label="Losing Trades" value={losingTrades.length} negative />
                  <StatItem
                    label="Win Rate"
                    value={run.win_rate !== null ? `${(run.win_rate * 100).toFixed(2)}%` : '—'}
                  />
                </div>
                <div className="grid grid-cols-2 gap-4 border-t border-slate-800/50 pt-4">
                  <StatItem label="Average Win" value={formatCurrency(avgWin)} positive />
                  <StatItem label="Average Loss" value={formatCurrency(avgLoss)} negative />
                  <StatItem label="Profit Factor" value={run.profit_factor?.toFixed(4) ?? '—'} />
                  <StatItem label="Expectancy" value={formatCurrency(run.expectancy ?? 0)} />
                </div>
                {pnlDistribution.length > 0 && (
                  <div className="border-t border-slate-800/50 pt-4">
                    <p className="text-xs font-medium text-slate-400 mb-3">PnL Distribution</p>
                    <ResponsiveContainer width="100%" height={200}>
                      <BarChart data={pnlDistribution} layout="vertical" margin={{ top: 5, right: 30, left: 0, bottom: 5 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#374151" vertical={false} />
                        <XAxis type="number" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={{ stroke: '#374151' }} tickLine={{ stroke: '#374151' }} />
                        <YAxis
                          dataKey="range"
                          type="category"
                          tick={{ fill: '#94a3b8', fontSize: 10 }}
                          axisLine={{ stroke: '#374151' }}
                          tickLine={{ stroke: '#374151' }}
                          width={100}
                        />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#1e293b',
                            border: '1px solid #334155',
                            borderRadius: '8px',
                          }}
                          formatter={(value: number) => [formatNumber(value), 'Trades']}
                        />
                        <Bar dataKey="count" fill="#3b82f6" radius={[0, 4, 4, 0]}>
                          {pnlDistribution.map((_, index) => (
                            <Cell key={`cell-${index}`} fill={index % 2 === 0 ? '#3b82f6' : '#60a5fa'} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Trading Costs</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <CostItem
                label="Trading Fees"
                value={run.total_fees}
                description="Exchange taker fees + slippage"
                isPositive={false}
              />
              <CostItem
                label="Funding PnL"
                value={run.total_funding_pnl}
                description="Funding rate cashflows"
                isPositive={run.total_funding_pnl >= 0}
              />
            </div>
            <div className="grid grid-cols-2 gap-4 border-t border-slate-800/50 pt-4">
              <CostItem
                label="Funding Payments"
                value={run.funding_payments_count}
                description="Total funding intervals"
                isCount
              />
              <CostItem
                label="Gross PnL"
                value={
                  run.total_net_pnl !== null &&
                  run.total_fees !== null &&
                  run.total_funding_pnl !== null
                    ? run.total_net_pnl + run.total_fees - run.total_funding_pnl
                    : null
                }
                description="Before fees & funding"
              />
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3 text-xs text-slate-400">
              <p className="font-medium text-slate-300 mb-1">Net PnL Breakdown</p>
              <p>
                Net PnL = Gross PnL − Trading Fees + Funding PnL
              </p>
              <p className="mt-1 font-mono">
                {formatCurrency(run.total_net_pnl)} ={' '}
                {formatCurrency(
                  run.total_net_pnl !== null &&
                  run.total_fees !== null &&
                  run.total_funding_pnl !== null
                    ? run.total_net_pnl + run.total_fees - run.total_funding_pnl
                    : null
                )} − {formatCurrency(run.total_fees)} + {formatCurrency(run.total_funding_pnl)}
              </p>
            </div>
          </CardContent>
        </Card>
      </div>

      {run.open_position && (
        <Card>
          <CardHeader>
            <CardTitle>Open Position</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <StatItem label="Side" value={run.open_position.side} />
              <StatItem label="Entry Price" value={formatCurrency(run.open_position.entry_price)} />
              <StatItem label="Quantity" value={run.open_position.quantity.toFixed(6)} />
              <StatItem
                label="Mark Price"
                value={formatCurrency(run.open_position.mark_price)}
              />
              <StatItem
                label="Unrealized PnL"
                value={formatCurrency(run.open_position.unrealized_pnl)}
                positive={run.open_position.unrealized_pnl >= 0}
              />
              <StatItem
                label="Funding PnL"
                value={formatCurrency(run.open_position.funding_pnl)}
                positive={run.open_position.funding_pnl >= 0}
              />
              <StatItem
                label="Funding Payments"
                value={run.open_position.funding_payments_count}
                isCount
              />
              <StatItem
                label="Entry Time"
                value={formatTimestamp(run.open_position.entry_timestamp_utc)}
              />
            </div>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Closed Trades ({run.closed_trades} trades)</CardTitle>
        </CardHeader>
        <CardContent>
          {run.trades.length === 0 ? (
            <EmptyState
              title="No closed trades"
              description="This run has no completed trades."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-800/50 bg-slate-900/50">
                    <th className="text-left font-medium text-slate-400 py-3 px-4">Entry Time</th>
                    <th className="text-left font-medium text-slate-400 py-3 px-4">Exit Time</th>
                    <th className="text-left font-medium text-slate-400 py-3 px-4">Side</th>
                    <th className="text-right font-medium text-slate-400 py-3 px-4">Entry Price</th>
                    <th className="text-right font-medium text-slate-400 py-3 px-4">Exit Price</th>
                    <th className="text-right font-medium text-slate-400 py-3 px-4">Quantity</th>
                    <th className="text-right font-medium text-slate-400 py-3 px-4">Gross PnL</th>
                    <th className="text-right font-medium text-slate-400 py-3 px-4">Fees</th>
                    <th className="text-right font-medium text-slate-400 py-3 px-4">Funding PnL</th>
                    <th className="text-right font-medium text-slate-400 py-3 px-4">Net PnL</th>
                    <th className="text-left font-medium text-slate-400 py-3 px-4">Exit Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {run.trades.map((trade) => (
                    <tr
                      key={`${trade.entry_timestamp_utc}-${trade.exit_timestamp_utc}`}
                      className="border-b border-slate-800/50 hover:bg-slate-800/30"
                    >
                      <td className="text-sm font-mono text-slate-300 py-3 px-4">
                        {formatTimestamp(trade.entry_timestamp_utc)}
                      </td>
                      <td className="text-sm font-mono text-slate-300 py-3 px-4">
                        {formatTimestamp(trade.exit_timestamp_utc)}
                      </td>
                      <td className="text-sm py-3 px-4">
                        <Badge variant={trade.side === 'LONG' ? 'success' : 'error'}>
                          {trade.side}
                        </Badge>
                      </td>
                      <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">
                        {trade.entry_price.toFixed(4)}
                      </td>
                      <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">
                        {trade.exit_price.toFixed(4)}
                      </td>
                      <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">
                        {trade.quantity.toFixed(6)}
                      </td>
                      <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">
                        {trade.gross_pnl.toFixed(4)}
                      </td>
                      <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right text-rose-400">
                        {trade.total_fees.toFixed(4)}
                      </td>
                      <td className="text-sm font-mono py-3 px-4 text-right">
                        <span
                          className={
                            trade.funding_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'
                          }
                        >
                          {trade.funding_pnl.toFixed(4)}
                        </span>
                      </td>
                      <td className="text-sm font-mono py-3 px-4 text-right">
                        <span className={pnlColor(trade.net_pnl)}>
                          {trade.net_pnl.toFixed(4)}
                        </span>
                      </td>
                      <td className="text-sm text-slate-300 py-3 px-4">{trade.exit_reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function RunDetailPage() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const [run, setRun] = useState<RunDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  console.log('[RunDetailPage] runId:', runId);

  useEffect(() => {
    console.log('[RunDetailPage] Fetching run detail for:', runId);
    apiClient
      .runDetail(runId!)
      .then((data) => {
        console.log('[RunDetailPage] Data received:', data);
        setRun(data);
        setLoading(false);
      })
      .catch((err) => {
        console.error('[RunDetailPage] Fetch error:', err);
        setError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
  }, [runId]);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <div className="w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin" />
        <p className="mt-4 text-sm text-slate-400">Loading run details...</p>
      </div>
    );
  }

  if (error || !run) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <h2 className="text-lg font-medium text-slate-200 mb-2">Error loading run</h2>
        <p className="text-sm text-slate-400">{error}</p>
        <Button onClick={() => navigate('/runs')}>Back to Runs</Button>
      </div>
    );
  }

  return <RunDetailContent run={run} />;
}

interface MetricCardProps {
  title: string;
  value: number | string | null | undefined;
  subtitle: string;
  isPercent?: boolean;
  isNegativeMetric?: boolean;
}

function MetricCard({
  title,
  value,
  subtitle,
  isPercent = false,
  isNegativeMetric = false,
}: MetricCardProps) {
  const numValue = typeof value === 'number' ? value : null;
  const displayValue =
    value === null || value === undefined || value === ''
      ? '—'
      : isPercent && typeof value === 'number'
        ? `${value.toFixed(2)}%`
        : typeof value === 'number'
          ? value.toFixed(4)
          : String(value);

  const colorClass = isNegativeMetric
    ? 'text-rose-400'
    : numValue !== null
      ? pnlColor(numValue)
      : 'text-slate-400';

  return (
    <Card className="flex flex-col gap-2">
      <span className="text-xs font-medium text-slate-400 uppercase tracking-wider">
        {title}
      </span>
      <span className={cn('text-lg font-mono font-bold', colorClass)}>
        {displayValue}
      </span>
      <p className="text-xs text-slate-500">{subtitle}</p>
    </Card>
  );
}

interface StatItemProps {
  label: string;
  value: string | number;
  positive?: boolean;
  negative?: boolean;
  isCount?: boolean;
}

function StatItem({
  label,
  value,
  positive,
  negative,
  isCount,
}: StatItemProps) {
  const numValue = typeof value === 'number' ? value : parseFloat(String(value));
  const isNum = !isNaN(numValue) && !isCount;
  const colorClass = positive
    ? 'text-emerald-400'
    : negative
      ? 'text-rose-400'
      : isNum && numValue !== undefined && numValue !== null
        ? pnlColor(numValue)
        : 'text-slate-300';

  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs font-medium text-slate-400">{label}</span>
      <span className={cn('font-mono text-sm', colorClass)}>
        {isCount ? value : isNum ? (typeof value === 'number' ? numValue.toFixed(4) : value) : value}
      </span>
    </div>
  );
}

interface CostItemProps {
  label: string;
  value: number | null | undefined;
  description: string;
  isPositive?: boolean;
  isCount?: boolean;
}

function CostItem({
  label,
  value,
  description,
  isPositive,
  isCount,
}: CostItemProps) {
  const displayValue =
    value === null || value === undefined
      ? '—'
      : isCount
        ? formatNumber(value)
        : isPositive !== undefined
          ? formatCurrency(value)
          : formatCurrency(value);

  const colorClass =
    value === null || value === undefined
      ? 'text-slate-400'
      : isPositive !== undefined
        ? value >= 0
          ? 'text-emerald-400'
          : 'text-rose-400'
        : pnlColor(value);

  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs font-medium text-slate-400">{label}</span>
      <span className={cn('font-mono text-base', colorClass)}>{displayValue}</span>
      <p className="text-xs text-slate-500">{description}</p>
    </div>
  );
}