import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from '@/components/ui/Table';
import { apiClient } from '@/lib/api';
import { RunListResponse } from '@/api/types';

export function ResearchRunsPage() {
  const [runs, setRuns] = useState<RunListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    apiClient.runs().then((data) => {
      setRuns(data);
      setLoading(false);
    }).catch((err) => {
      setError(err.message);
      setLoading(false);
    });
  }, []);

  const [error, setError] = useState<string | null>(null);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <div className="w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin" />
        <p className="mt-4 text-sm text-slate-400">Loading runs...</p>
      </div>
  );
  }

  if (error || !runs) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <h2 className="text-lg font-medium text-slate-200 mb-2">Error loading runs</h2>
        <p className="text-sm text-slate-400">{error}</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Research Runs</h1>
          <p className="text-sm text-slate-400 mt-1">
            View and manage all your historical backtest and walk-forward runs
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="secondary">{runs.runs.length} Runs</Badge>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Run History</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHeaderCell>Run ID</TableHeaderCell>
                  <TableHeaderCell>Type</TableHeaderCell>
                  <TableHeaderCell>Symbol</TableHeaderCell>
                  <TableHeaderCell>Strategy</TableHeaderCell>
                  <TableHeaderCell>Net PnL</TableHeaderCell>
                  <TableHeaderCell>Return</TableHeaderCell>
                  <TableHeaderCell>Created</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                {runs.runs.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="text-center py-8 text-slate-400">
                      No runs found. Start by running a backtest.
                    </td>
                  </tr>
                ) : (
                  runs.runs.map((run) => (
                    <TableRow
                      key={run.run_id}
                      className="hover:bg-slate-800/30 cursor-pointer"
                      onClick={() => navigate(`/runs/${run.run_id}`)}
                    >
                      <TableCell className="text-sm text-slate-300 truncate max-w-[200px]">{run.run_id}</TableCell>
                      <TableCell className="text-sm text-slate-300">
                        <Badge variant="secondary">{run.run_type}</Badge>
                      </TableCell>
                      <TableCell className="text-sm text-slate-300">{run.symbol}</TableCell>
                      <TableCell className="text-sm text-slate-300">{run.strategy_name}</TableCell>
                      <TableCell className="text-sm font-mono text-slate-300">
                        <span className={run.total_net_pnl! > 0 ? 'text-emerald-400' : 'text-rose-400'}>
                          {run.total_net_pnl !== null ? `${run.total_net_pnl.toFixed(4)}` : '—'}
                        </span>
                      </TableCell>
                      <TableCell className="text-sm font-mono text-slate-300">
                        {run.total_return_pct !== null ? `${run.total_return_pct.toFixed(2)}%` : '—'}
                      </TableCell>
                      <TableCell className="text-sm text-slate-300">{run.created_at_utc}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
