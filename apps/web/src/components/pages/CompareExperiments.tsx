import { useEffect, useMemo, useState } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { EmptyState } from '@/components/ui/EmptyState';
import { apiClient } from '@/lib/api';
import { ComparisonResponse, RunComparisonRow, RunSummary } from '@/api/types';
import {
  cn,
  formatCurrency,
  formatNumber,
  formatTimestamp,
  pnlColor,
} from '@/lib/utils';

const PAGE_SIZE = 50;
const MIN_RUNS = 2;
const MAX_RUNS = 10;

type RunTypeFilter = 'all' | 'backtest' | 'walk_forward';

const RUN_TYPE_FILTERS: Array<{ value: RunTypeFilter; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'backtest', label: 'Backtest' },
  { value: 'walk_forward', label: 'Walk-forward' },
];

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

function formatReturnPct(value: number | null): string {
  return value !== null ? `${value.toFixed(2)}%` : '—';
}

export function CompareExperimentsPage() {
  const [availableRuns, setAvailableRuns] = useState<RunSummary[]>([]);
  const [selectedRuns, setSelectedRuns] = useState<RunSummary[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [runTypeFilter, setRunTypeFilter] = useState<RunTypeFilter>('all');

  const [loadingDiscovery, setLoadingDiscovery] = useState(true);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [nextOffset, setNextOffset] = useState(0);

  const [selectionNotice, setSelectionNotice] = useState<string | null>(null);

  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [comparing, setComparing] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    setLoadingDiscovery(true);
    apiClient
      .runs({ limit: PAGE_SIZE, offset: 0 })
      .then((page) => {
        if (cancelled) return;
        setAvailableRuns(page.runs);
        // The backend reports total = page length, so infer "more pages" from
        // whether the page was filled to PAGE_SIZE.
        setHasMore(page.runs.length === PAGE_SIZE);
        setNextOffset(page.runs.length);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setDiscoveryError(
            err instanceof Error ? err.message : String(err),
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingDiscovery(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const selectedIds = useMemo(
    () => new Set(selectedRuns.map((run) => run.run_id)),
    [selectedRuns],
  );

  const filteredRuns = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return availableRuns.filter((run) => {
      if (runTypeFilter !== 'all' && run.run_type !== runTypeFilter) {
        return false;
      }
      if (!query) return true;
      return (
        run.run_id.toLowerCase().includes(query) ||
        run.symbol.toLowerCase().includes(query) ||
        run.strategy_name.toLowerCase().includes(query)
      );
    });
  }, [availableRuns, searchQuery, runTypeFilter]);

  const isMaxSelected = selectedRuns.length >= MAX_RUNS;

  const addRun = (run: RunSummary) => {
    if (selectedIds.has(run.run_id)) {
      setSelectionNotice('That run is already selected.');
      return;
    }
    if (selectedRuns.length >= MAX_RUNS) {
      setSelectionNotice(`You can compare at most ${MAX_RUNS} runs.`);
      return;
    }
    setSelectionNotice(null);
    setSelectedRuns((current) => [...current, run]);
    setComparison(null);
    setCompareError(null);
  };

  const removeRun = (runId: string) => {
    setSelectionNotice(null);
    setSelectedRuns((current) =>
      current.filter((run) => run.run_id !== runId),
    );
    setComparison(null);
    setCompareError(null);
  };

  const loadMore = async () => {
    if (loadingMore || !hasMore || loadingDiscovery) return;

    setLoadingMore(true);
    setLoadMoreError(null);
    try {
      const page = await apiClient.runs({
        limit: PAGE_SIZE,
        offset: nextOffset,
      });
      setAvailableRuns((current) => {
        const seen = new Set(current.map((run) => run.run_id));
        const merged = [...current];
        for (const run of page.runs) {
          if (!seen.has(run.run_id)) {
            seen.add(run.run_id);
            merged.push(run);
          }
        }
        return merged;
      });
      // Advance the pagination cursor by the raw number of records returned,
      // independent of how many unique runs were actually merged in.
      setNextOffset((current) => current + page.runs.length);
      setHasMore(page.runs.length === PAGE_SIZE);
    } catch (err) {
      // Keep hasMore true so the same page can be retried; preserve already
      // loaded runs and surface the error inline next to the Load More control.
      setLoadMoreError(
        err instanceof Error ? err.message : String(err),
      );
    } finally {
      setLoadingMore(false);
    }
  };

  const handleCompare = async () => {
    if (selectedRuns.length < MIN_RUNS) return;

    setComparing(true);
    setCompareError(null);
    setComparison(null);

    try {
      const result = await apiClient.compare(
        selectedRuns.map((run) => run.run_id),
      );
      setComparison(result);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : String(err));
    } finally {
      setComparing(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-50">Compare Experiments</h1>
        <p className="mt-1 text-sm text-slate-400">
          Select two or more registered research runs to compare side by side.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Available Runs</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-col gap-3 md:flex-row md:items-center">
            <Input
              placeholder="Search by run ID, symbol, or strategy"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.currentTarget.value)}
              disabled={loadingDiscovery}
            />
            <div className="flex flex-wrap gap-2">
              {RUN_TYPE_FILTERS.map((filter) => (
                <Button
                  key={filter.value}
                  variant={runTypeFilter === filter.value ? 'default' : 'outline'}
                  size="sm"
                  onClick={() => setRunTypeFilter(filter.value)}
                  disabled={loadingDiscovery}
                >
                  {filter.label}
                </Button>
              ))}
            </div>
          </div>

          {loadingDiscovery ? (
            <div className="flex flex-col items-center justify-center py-12 text-center">
              <div className="h-8 w-8 animate-spin rounded-full border-4 border-blue-500 border-t-transparent" />
              <p className="mt-4 text-sm text-slate-400">Loading runs...</p>
            </div>
          ) : discoveryError ? (
            <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-4">
              <h3 className="text-sm font-medium text-rose-400">
                Cannot load runs
              </h3>
              <p className="mt-1 break-words text-sm text-rose-400/80">
                {discoveryError}
              </p>
            </div>
          ) : availableRuns.length === 0 ? (
            <EmptyState
              title="No registered runs"
              description="Run a backtest or walk-forward validation to populate the registry."
            />
          ) : filteredRuns.length === 0 ? (
            <EmptyState
              title="No runs match your search"
              description="Try a different search term or run-type filter."
            />
          ) : (
            <div className="space-y-2">
              {filteredRuns.map((run) => {
                const selected = selectedIds.has(run.run_id);
                return (
                  <div
                    key={run.run_id}
                    className={cn(
                      'flex flex-col gap-3 rounded-lg border p-3 transition-colors md:flex-row md:items-center md:justify-between',
                      selected
                        ? 'border-blue-500/40 bg-blue-500/5'
                        : 'border-slate-800 bg-slate-900/40 hover:border-slate-700',
                    )}
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="secondary">{run.run_type}</Badge>
                        <span className="text-sm font-medium text-slate-200">
                          {run.symbol}
                        </span>
                        <span className="text-xs text-slate-500">
                          {run.strategy_name}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                        <span className="font-mono text-slate-400">
                          {run.run_id.slice(0, 8)}
                        </span>
                        <span>{formatTimestamp(run.created_at_utc)}</span>
                      </div>
                    </div>

                    <div className="flex items-center gap-4">
                      <div className="text-right">
                        <p
                          className={cn(
                            'font-mono text-sm',
                            pnlColor(run.total_net_pnl),
                          )}
                        >
                          {formatCurrency(run.total_net_pnl)}
                        </p>
                        <p className="text-xs text-slate-500">
                          {formatReturnPct(run.total_return_pct)}
                        </p>
                      </div>
                      <div className="hidden text-right sm:block">
                        <p className="font-mono text-sm text-slate-300">
                          {run.closed_trades !== null
                            ? formatNumber(run.closed_trades)
                            : '—'}
                        </p>
                        <p className="text-xs text-slate-500">trades</p>
                      </div>
                      <Button
                        size="sm"
                        variant={selected ? 'outline' : 'default'}
                        onClick={() => addRun(run)}
                        disabled={selected || isMaxSelected || comparing}
                      >
                        {selected ? 'Selected' : 'Add'}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {!loadingDiscovery && !discoveryError && hasMore && (
            <div className="space-y-2">
              {loadMoreError && (
                <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 text-sm text-amber-400">
                  <p className="break-words">{loadMoreError}</p>
                  <p className="mt-1 text-xs text-amber-400/70">
                    Your loaded runs are still available. You can retry loading
                    the next page.
                  </p>
                </div>
              )}
              <div className="flex justify-center pt-2">
                <Button
                  variant="outline"
                  onClick={loadMore}
                  disabled={loadingMore}
                >
                  {loadingMore
                    ? 'Loading more...'
                    : loadMoreError
                      ? 'Retry Load More'
                      : 'Load More'}
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>
            Selected Runs ({selectedRuns.length}/{MAX_RUNS})
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {selectedRuns.length === 0 ? (
            <p className="text-sm text-slate-400">
              No runs selected yet. Add runs from the list above.
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {selectedRuns.map((run) => (
                <div
                  key={run.run_id}
                  className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-800/50 px-3 py-2"
                >
                  <span className="text-xs font-mono text-slate-300">
                    {run.run_id.slice(0, 8)}
                  </span>
                  <span className="text-xs text-slate-500">{run.symbol}</span>
                  <button
                    type="button"
                    onClick={() => removeRun(run.run_id)}
                    disabled={comparing}
                    className="rounded p-1 text-slate-400 hover:bg-slate-700 hover:text-slate-200"
                    aria-label={`Remove run ${run.run_id}`}
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
          )}

          {selectionNotice && (
            <p className="text-sm text-amber-400">{selectionNotice}</p>
          )}

          <div className="flex flex-col gap-2 border-t border-slate-800 pt-4 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-slate-500">
              {selectedRuns.length < MIN_RUNS
                ? `Select at least ${MIN_RUNS} runs to compare.`
                : isMaxSelected
                  ? `Maximum of ${MAX_RUNS} runs selected.`
                  : `${selectedRuns.length} runs selected.`}
            </p>
            <Button
              onClick={handleCompare}
              disabled={selectedRuns.length < MIN_RUNS || comparing}
            >
              {comparing ? 'Comparing...' : 'Compare'}
            </Button>
          </div>
        </CardContent>
      </Card>

      {compareError && (
        <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-4">
          <h3 className="text-sm font-medium text-rose-400">Error</h3>
          <p className="text-sm text-rose-400/80">{compareError}</p>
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
                  <div key={index}>• {note}</div>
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
                              ? '—'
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
