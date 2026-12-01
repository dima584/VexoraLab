import { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { apiClient } from '@/lib/api';
import { RunDetailResponse } from '@/api/types';

export function RunDetailPage() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const [run, setRun] = useState<RunDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient.runDetail(runId!).then((data) => {
      setRun(data);
      setLoading(false);
    }).catch((err) => {
      setError(err.message);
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

  const totalReturnPct =
    run.initial_balance !== 0
      ? (run.total_net_pnl / run.initial_balance) * 100
      : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Run Details</h1>
          <p className="text-sm text-slate-400 mt-1">
            {run.run_type === 'walk_forward' ? 'Walk-Forward Validation' : 'Historical Backtest'}
          </p>
        </div>
        <Badge variant="secondary">{run.run_type}</Badge>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        <MetricCard title="Total Net PnL" value={run.total_net_pnl} subtitle="Total net PnL" />
        <MetricCard title="Total Return" value={totalReturnPct} subtitle="Return percentage" />
        <MetricCard title="Total Fees" value={run.total_fees} subtitle="Trading fees" />
        <MetricCard title="Funding PnL" value={run.total_funding_pnl} subtitle="Funding cashflows" />
        <MetricCard title="Closed Trades" value={run.closed_trades} subtitle="Completed trades" />
        <MetricCard title="Max Drawdown" value={run.max_drawdown_absolute} subtitle="Max drawdown" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <MetricCard title="Sharpe Ratio" value={run.sharpe_ratio} subtitle="Risk-adjusted return" />
        <MetricCard title="Win Rate" value={run.win_rate} subtitle="Win rate percentage" />
        <MetricCard title="Profit Factor" value={run.profit_factor} subtitle="Profit factor" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Open Position</CardTitle>
          </CardHeader>
          <CardContent>
            {run.open_position ? (
              <div className="space-y-2">
                <div className="flex justify-between text-sm">
                  <span className="text-slate-400">Side</span>
                  <span className="text-slate-200 font-mono">{run.open_position.side}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-400">Entry Price</span>
                  <span className="text-slate-200 font-mono">{run.open_position.entry_price}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-400">Quantity</span>
                  <span className="text-slate-200 font-mono">{run.open_position.quantity}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-400">Unrealized PnL</span>
                  <span className={`text-sm text-slate-300 font-mono ${run.open_position.unrealized_pnl! > 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                    {run.open_position.unrealized_pnl!.toFixed(4)}
                  </span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-slate-400">Funding PnL</span>
                  <span className={`text-sm text-slate-300 font-mono ${run.open_position.funding_pnl! > 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                    {run.open_position.funding_pnl!.toFixed(4)}
                  </span>
                </div>
              </div>
            ) : (
              <div className="text-sm text-slate-400">No open position</div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Equity Curve</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="h-64 flex items-center justify-center text-slate-400">
              {run.equity_curve.length === 0 ? (
                <p>No equity curve data available</p>
              ) : (
                <p className="text-sm text-slate-400">Equity curve visualization coming soon</p>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Trade History ({run.closed_trades} trades)</CardTitle>
          </CardHeader>
          <CardContent>
            {run.trades.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-8 text-center text-slate-400">
                No closed trades
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-slate-800/50 bg-slate-900/50">
                      <th className="text-left font-medium text-slate-400 py-3 px-4">Entry Time</th>
                      <th className="text-left font-medium text-slate-400 py-3 px-4">Side</th>
                      <th className="text-right font-medium text-slate-400 py-3 px-4">Entry Price</th>
                      <th className="text-right font-medium text-slate-400 py-3 px-4">Exit Price</th>
                      <th className="text-right font-medium text-slate-400 py-3 px-4">Net PnL</th>
                      <th className="text-right font-medium text-slate-400 py-3 px-4">Fees</th>
                      <th className="text-right font-medium text-slate-400 py-3 px-4">Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {run.trades.map((trade) => (
                      <tr key={`${trade.entry_timestamp_utc}-${trade.exit_timestamp_utc}`} className="border-b border-slate-800/50">
                        <td className="text-sm font-mono text-slate-300 py-3 px-4">{trade.entry_timestamp_utc}</td>
                        <td className="text-sm text-slate-300 py-3 px-4">
                          <Badge variant={trade.side === 'LONG' ? 'success' : 'error'}>{trade.side}</Badge>
                        </td>
                        <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">{trade.entry_price}</td>
                        <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">{trade.exit_price}</td>
                        <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">
                          <span className={trade.net_pnl! > 0 ? 'text-emerald-400' : 'text-rose-400'}>
                            {trade.net_pnl.toFixed(4)}
                          </span>
                        </td>
                        <td className="text-sm font-mono text-slate-300 py-3 px-4 text-right">
                          <span className={trade.total_fees! > 0 ? 'text-rose-400' : 'text-slate-300'}>
                            {trade.total_fees.toFixed(4)}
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
      <span className="text-xs font-medium text-slate-400 uppercase tracking-wider">{title}</span>
      <span className={`${pnlColor(value)} text-lg font-mono font-bold`}>
        {value !== null ? (subtitle.includes('Return') ? `${value.toFixed(2)}%` : value.toFixed(4)) : '—'}
      </span>
      <p className="text-xs text-slate-500">{subtitle}</p>
    </Card>
  );
}

function pnlColor(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'text-slate-400';
  return value >= 0 ? 'text-emerald-400' : 'text-rose-400';
}
