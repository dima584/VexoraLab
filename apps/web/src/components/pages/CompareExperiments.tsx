import { useState, type KeyboardEvent } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { apiClient } from '@/lib/api';
import { ComparisonResponse, RunComparisonRow } from '@/api/types';

const comparisonMetrics: Array<{
  key: keyof RunComparisonRow;
  label: string;
}> = [
  { key: 'total_net_pnl', label: 'Net PnL' },
  { key: 'total_return_pct', label: 'Return (%)' },
  { key: 'total_fees', label: 'Total Fees' },
  { key: 'total_funding_pnl', label: 'Funding PnL' },
  { key: 'closed_trades', label: 'Closed Trades' },
  { key: 'win_rate', label: 'Win Rate' },
  { key: 'profit_factor', label: 'Profit Factor' },
  { key: 'expectancy', label: 'Expectancy' },
  { key: 'max_drawdown', label: 'Max Drawdown' },
  { key: 'sharpe_ratio', label: 'Sharpe Ratio' },
  { key: 'sortino_ratio', label: 'Sortino Ratio' },
];

export function CompareExperimentsPage() {
  const [runIds, setRunIds] = useState<string[]>([]);
  const [runIdInput, setRunIdInput] = useState('');
  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAddRunId = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== 'Enter') return;

    event.preventDefault();
    const value = runIdInput.trim();

    if (!value || runIds.includes(value) || runIds.length >= 10) return;

    setRunIds((current) => [...current, value]);
    setRunIdInput('');
  };

  const handleRemoveRun = (id: string) => {
    setRunIds((current) => current.filter((runId) => runId !== id));
    setComparison(null);
  };

  const handleCompare = async () => {
    if (runIds.length < 2) return;

    setLoading(true);
    setError(null);
    setComparison(null);

    try {
      const result = await apiClient.compare(runIds);
      setComparison(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-slate-50">Compare Experiments</h1>
      <p className="text-sm text-slate-400">
        Compare two or more research runs side by side
      </p>

      <Card>
        <CardHeader>
          <CardTitle>Select Runs</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex flex-col gap-4">
            <div className="flex items-center gap-3">
              <Input
                placeholder="Enter run ID and press Enter"
                value={runIdInput}
                onChange={(event) => setRunIdInput(event.currentTarget.value)}
                onKeyDown={handleAddRunId}
                disabled={runIds.length >= 10 || loading}
              />
              <Button
                onClick={handleCompare}
                disabled={runIds.length < 2 || loading}
              >
                {loading ? 'Comparing...' : 'Compare'}
              </Button>
            </div>

            <div className="flex flex-wrap gap-2">
              {runIds.map((id) => (
                <div
                  key={id}
                  className="flex items-center gap-2 bg-slate-800/50 border border-slate-800 rounded-lg px-3 py-2"
                >
                  <span className="text-xs font-mono text-slate-300 truncate max-w-[200px]">
                    {id}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleRemoveRun(id)}
                    disabled={loading}
                    className="p-1 hover:bg-slate-700 rounded text-slate-400 hover:text-slate-200"
                    aria-label={`Remove run ${id}`}
                  >
                    ?
                  </button>
                </div>
              ))}
            </div>
          </div>
        </CardContent>
      </Card>

      {error && (
        <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-4">
          <h3 className="text-sm font-medium text-rose-400">Error</h3>
          <p className="text-sm text-rose-400/80">{error}</p>
        </div>
      )}

      {comparison && (
        <Card>
          <CardHeader>
            <CardTitle>Comparison Results</CardTitle>
          </CardHeader>
          <CardContent>
            {comparison.compatible ? (
              <Badge variant="success">Compatible runs</Badge>
            ) : (
              <Badge variant="error">Incompatible configurations</Badge>
            )}

            {comparison.incompatibility_notes.length > 0 && (
              <div className="mt-2 text-sm text-rose-400">
                {comparison.incompatibility_notes.map((note, index) => (
                  <div key={index}>? {note}</div>
                ))}
              </div>
            )}

            <div className="mt-6 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-800/50 bg-slate-900/50">
                    <th className="text-left font-medium text-slate-400 py-3 px-4">
                      Metric
                    </th>
                    {comparison.runs.map((run) => (
                      <th
                        key={run.run_id}
                        className="text-left font-medium text-slate-300 py-3 px-4 truncate max-w-[200px]"
                      >
                        {run.run_type} ({run.run_id.slice(0, 8)}...)
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {comparisonMetrics.map(({ key, label }) => (
                    <tr key={key} className="border-b border-slate-800/50">
                      <td className="text-sm font-medium text-slate-300 py-3 px-4">
                        {label}
                      </td>
                      {comparison.runs.map((run) => {
                        const value: unknown = run[key];

                        return (
                          <td
                            key={run.run_id}
                            className="text-sm text-slate-200 py-3 px-4"
                          >
                            {value === null || value === undefined
                              ? '?'
                              : typeof value === 'number'
                                ? key === 'closed_trades'
                                  ? String(value)
                                  : `${value.toFixed(4)}${
                                      key === 'total_return_pct' || key === 'win_rate'
                                        ? '%'
                                        : ''
                                    }`
                                : String(value)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
