import { useEffect, useState } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { pnlColor } from '@/lib/utils';
import { apiClient } from '@/lib/api';
import { OverviewResponse } from '@/api/types';

export function OverviewPage() {
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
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
          <div className="h-64 flex items-center justify-center text-slate-400">
            <p>Equity curve chart will be displayed here when trades are available.</p>
          </div>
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
