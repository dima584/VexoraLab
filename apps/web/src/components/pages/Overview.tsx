import { useEffect, useState } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { EmptyState } from '@/components/ui/EmptyState';
import { pnlColor, formatCurrency, formatTimestamp } from '@/lib/utils';
import { apiClient } from '@/lib/api';
import { OverviewResponse, EquityPoint } from '@/api/types';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts';

export function OverviewPage() {
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [equityCurve, setEquityCurve] = useState<EquityPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [equityLoading, setEquityLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient
      .overview()
      .then((data) => {
        setOverview(data);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.message);
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    const runId = overview?.latest_run?.run_id;
    if (!runId) {
      setEquityCurve([]);
      setEquityLoading(false);
      return;
    }

    let cancelled = false;

    const fetchEquityCurve = async () => {
      setEquityCurve([]);
      setEquityLoading(true);
      try {
        const runDetail = await apiClient.runDetail(runId);
        if (!cancelled) {
          setEquityCurve(runDetail.equity_curve || []);
        }
      } catch {
        if (!cancelled) {
          setEquityCurve([]);
        }
      } finally {
        if (!cancelled) {
          setEquityLoading(false);
        }
      }
    };

    fetchEquityCurve();

    return () => {
      cancelled = true;
    };
  }, [overview?.latest_run?.run_id]);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <div className="w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin" />
        <p className="mt-4 text-sm text-slate-400">Loading overview...</p>
      </div>
  );
  }

  if (error || !overview) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <h2 className="text-lg font-medium text-slate-200 mb-2">Error loading overview</h2>
        <p className="text-sm text-slate-400">{error}</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Overview</h1>
          <p className="text-sm text-slate-400 mt-1">
            At-a-glance view of your research backtests and portfolio metrics
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant={overview.latest_run ? 'success' : 'secondary'}>
            {overview.latest_run ? 'Active' : 'No Data'}
          </Badge>
          <Badge variant="secondary">{overview.run_count} Runs</Badge>
        </div>
      </div>

      {/* Key Metrics Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
        <MetricCard
          title="Net PnL"
          value={overview.selected_metrics.total_net_pnl ?? null}
          subtitle="Total realized PnL"
        />
        <MetricCard
          title="Return"
          value={overview.selected_metrics.total_return_pct ?? null}
          subtitle="Total return percentage"
        />
        <MetricCard
          title="Max Drawdown"
          value={overview.selected_metrics.max_drawdown ?? null}
          subtitle="Maximum drawdown on latest run"
        />
        <MetricCard
          title="Sharpe Ratio"
          value={overview.selected_metrics.sharpe_ratio ?? null}
          subtitle="Risk-adjusted return on latest run"
        />
      </div>

      {/* Equity Curve */}
      <Card className="mt-6">
        <CardHeader>
          <CardTitle>Equity Curve</CardTitle>
        </CardHeader>
        <CardContent>
          {equityLoading ? (
            <div className="h-64 flex items-center justify-center text-slate-400">
              <div className="w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin" />
              <p className="ml-4 text-sm">Loading equity curve...</p>
            </div>
          ) : equityCurve.length === 0 ? (
            <EmptyState
              title="No equity curve data"
              description="Equity curve data is not available for the latest run."
            />
          ) : (
            <div className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={equityCurve} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                  <defs>
                    <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                  <XAxis
                    dataKey="timestamp_utc"
                    tickFormatter={(value) => formatTimestamp(value)}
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
                    labelFormatter={(value) => formatTimestamp(value)}
                    formatter={(value: number) => [formatCurrency(value), 'Equity']}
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

      {/* Recent Runs */}
      <Card className="mt-6">
        <CardHeader>
          <CardTitle>Recent Runs</CardTitle>
        </CardHeader>
        <CardContent>
          {overview.recent_runs.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-8 text-center text-slate-400">
              No recent runs. Start by running a backtest.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-800/50 bg-slate-900/50">
                    <th className="text-left font-medium text-slate-300 py-3 px-4">Run ID</th>
                    <th className="text-left font-medium text-slate-300 py-3 px-4">Type</th>
                    <th className="text-left font-medium text-slate-300 py-3 px-4">Symbol</th>
                    <th className="text-left font-medium text-slate-300 py-3 px-4">Strategy</th>
                    <th className="text-left font-medium text-slate-300 py-3 px-4">Net PnL</th>
                    <th className="text-left font-medium text-slate-300 py-3 px-4">Created</th>
                  </tr>
                </thead>
                <tbody>
                  {overview.recent_runs.map((run) => (
                    <tr key={run.run_id} className="border-b border-slate-800/20">
                      <td className="text-sm text-slate-300 py-3 px-4 truncate">{run.run_id}</td>
                      <td className="text-sm text-slate-300 py-3 px-4">
                        <Badge variant="secondary">{run.run_type}</Badge>
                      </td>
                      <td className="text-sm text-slate-300 py-3 px-4">{run.symbol}</td>
                      <td className="text-sm text-slate-300 py-3 px-4">{run.strategy_name}</td>
                      <td className="text-sm text-slate-300 py-3 px-4">
                        <span className={run.total_net_pnl !== null && run.total_net_pnl > 0 ? 'text-emerald-400' : 'text-rose-400'}>
                          {run.total_net_pnl !== null ? `${run.total_net_pnl.toFixed(4)}` : '—'}
                        </span>
                      </td>
                      <td className="text-sm text-slate-300 py-3 px-4">{run.created_at_utc}</td>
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

interface MetricCardProps {
  title: string;
  value: number | null;
  subtitle: string;
}

function MetricCard({ title, value, subtitle }: MetricCardProps) {
  return (
    <Card className="flex flex-col gap-2">
      <div className="flex items-baseline gap-2">
        <span className="text-xs font-medium text-slate-400 uppercase tracking-wider">{title}</span>
        <span className={`${pnlColor(value)} text-lg font-mono font-bold`}>
          {value != null ? (title === 'Return' ? `${value.toFixed(2)}%` : value.toFixed(4)) : '—'}
        </span>
      </div>
      <p className="text-xs text-slate-500">{subtitle}</p>
    </Card>
  );
}
