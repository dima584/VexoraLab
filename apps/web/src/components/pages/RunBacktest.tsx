import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Label } from '@/components/ui/Label';
import { apiClient } from '@/lib/api';
import type {
  BacktestRequest,
  BacktestResponse,
  DatasetSummary,
} from '@/api/types';

const selectClassName =
  'w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 disabled:opacity-50';

export function RunBacktestPage() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [datasetsLoading, setDatasetsLoading] = useState(true);
  const [datasetError, setDatasetError] = useState<string | null>(null);

  const [formData, setFormData] = useState<BacktestRequest>({
    symbol: 'BTC/USDT:USDT',
    tf_minutes: 60,
    dataset_id: '',
    funding_dataset_id: null,
    strategy_name: 'SMA Crossover',
    quantity: 0.001,
    stop_loss_pct: 0.05,
    take_profit_pct: 0.10,
    fast_window: 5,
    slow_window: 10,
    initial_balance: 1000,
    leverage: 1,
    max_margin_utilization: 0.60,
    taker_fee_rate: 0.0004,
    slippage_rate: 0.0005,
  });

  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BacktestResponse | null>(null);

  useEffect(() => {
    let cancelled = false;

    apiClient.datasets()
      .then((response) => {
        if (cancelled) return;

        const loaded = response.datasets;
        const ohlcv = loaded.filter((item) => item.data_type === 'ohlcv');

        setDatasets(loaded);

        const preferred =
          ohlcv.find(
            (item) =>
              item.symbol === 'BTC/USDT:USDT' &&
              item.tf_minutes === 60
          ) ?? ohlcv[0];

        if (preferred) {
          setFormData((current) => ({
            ...current,
            dataset_id: preferred.dataset_id,
            symbol: preferred.symbol,
            tf_minutes: preferred.tf_minutes ?? current.tf_minutes,
          }));
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setDatasetError(
            err instanceof Error ? err.message : String(err)
          );
        }
      })
      .finally(() => {
        if (!cancelled) setDatasetsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const ohlcvDatasets = useMemo(
    () => datasets.filter((item) => item.data_type === 'ohlcv'),
    [datasets]
  );

  const selectedDataset = ohlcvDatasets.find(
    (item) => item.dataset_id === formData.dataset_id
  );

  const fundingDatasets = useMemo(
    () =>
      datasets.filter(
        (item) =>
          item.data_type === 'funding_rate' &&
          (!selectedDataset || item.symbol === selectedDataset.symbol)
      ),
    [datasets, selectedDataset]
  );

  const handleDatasetChange = (datasetId: string) => {
    const selected = ohlcvDatasets.find(
      (item) => item.dataset_id === datasetId
    );

    setFormData((current) => ({
      ...current,
      dataset_id: datasetId,
      symbol: selected?.symbol ?? current.symbol,
      tf_minutes: selected?.tf_minutes ?? current.tf_minutes,
      funding_dataset_id: null,
    }));

    setResult(null);
    setError(null);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (!selectedDataset) {
      setError('Select a valid OHLCV dataset before starting the backtest.');
      return;
    }

    if (formData.fast_window >= formData.slow_window) {
      setError('Slow SMA Window must be greater than Fast SMA Window.');
      return;
    }

    setIsLoading(true);
    setError(null);
    setResult(null);

    try {
      const payload: BacktestRequest = {
        ...formData,
        dataset_id: selectedDataset.dataset_id,
        symbol: selectedDataset.symbol,
        tf_minutes: selectedDataset.tf_minutes ?? formData.tf_minutes,
        funding_dataset_id: formData.funding_dataset_id || null,
      };

      const response = await apiClient.backtest(payload);
      setResult(response);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setIsLoading(false);
    }
  };

  const metric = (key: string): string => {
    const value = result?.summary_metrics[key];
    return typeof value === 'number' ? value.toFixed(4) : '?';
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-50">Run Backtest</h1>
        <p className="mt-1 text-sm text-slate-400">
          Configure and execute a historical SMA Crossover backtest.
        </p>
      </div>

      {datasetError && (
        <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-4">
          <p className="text-sm text-rose-400">
            Cannot load datasets: {datasetError}
          </p>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Market Data</CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="dataset_id">OHLCV Dataset</Label>
                <select
                  id="dataset_id"
                  className={selectClassName}
                  value={formData.dataset_id}
                  onChange={(event) => handleDatasetChange(event.currentTarget.value)}
                  disabled={datasetsLoading || ohlcvDatasets.length === 0}
                  required
                >
                  <option value="">
                    {datasetsLoading ? 'Loading datasets...' : 'Select dataset'}
                  </option>
                  {ohlcvDatasets.map((dataset) => (
                    <option key={dataset.dataset_id} value={dataset.dataset_id}>
                      {dataset.symbol} ? {dataset.tf_minutes ?? 'N/A'}m ?
                      {' '}{dataset.row_count.toLocaleString()} rows ?
                      {' '}{dataset.dataset_id.slice(0, 10)}
                    </option>
                  ))}
                </select>
                {selectedDataset && (
                  <p className="text-xs text-slate-500">
                    {selectedDataset.first_timestamp_utc} ? {selectedDataset.last_timestamp_utc}
                  </p>
                )}
                {!datasetsLoading && ohlcvDatasets.length === 0 && (
                  <p className="text-xs text-rose-400">
                    No OHLCV datasets registered. Check Market Data.
                  </p>
                )}
              </div>

              <div className="space-y-2">
                <Label htmlFor="funding_dataset_id">
                  Funding Dataset (optional)
                </Label>
                <select
                  id="funding_dataset_id"
                  className={selectClassName}
                  value={formData.funding_dataset_id ?? ''}
                  onChange={(event) => {
                    const fundingDatasetId = event.currentTarget.value || null;
                    setFormData((current) => ({
                      ...current,
                      funding_dataset_id: fundingDatasetId,
                    }));
                  }}
                  disabled={datasetsLoading || !selectedDataset}
                >
                  <option value="">No funding data</option>
                  {fundingDatasets.map((dataset) => (
                    <option key={dataset.dataset_id} value={dataset.dataset_id}>
                      {dataset.symbol} ? {dataset.row_count.toLocaleString()} events ?
                      {' '}{dataset.dataset_id.slice(0, 10)}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-slate-500">
                  Funding is optional. Without it, funding PnL is not included.
                </p>
              </div>
            </div>

            {selectedDataset && (
              <div className="flex flex-wrap gap-3 rounded-lg border border-slate-800 bg-slate-900/40 p-3">
                <div>
                  <p className="text-xs text-slate-500">Symbol</p>
                  <p className="text-sm font-medium text-slate-200">
                    {selectedDataset.symbol}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Timeframe</p>
                  <p className="text-sm font-medium text-slate-200">
                    {selectedDataset.tf_minutes} minutes
                  </p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Candles</p>
                  <p className="text-sm font-medium text-slate-200">
                    {selectedDataset.row_count.toLocaleString()}
                  </p>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle>Position & Risk</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="quantity">Quantity</Label>
                <Input
                  id="quantity"
                  type="number"
                  min="0.00000001"
                  step="any"
                  value={formData.quantity}
                  onChange={(e) =>
                    setFormData({ ...formData, quantity: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="stop_loss_pct">Stop Loss (decimal)</Label>
                <Input
                  id="stop_loss_pct"
                  type="number"
                  min="0.000001"
                  step="any"
                  value={formData.stop_loss_pct}
                  onChange={(e) =>
                    setFormData({ ...formData, stop_loss_pct: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="take_profit_pct">Take Profit (decimal)</Label>
                <Input
                  id="take_profit_pct"
                  type="number"
                  min="0.000001"
                  step="any"
                  value={formData.take_profit_pct}
                  onChange={(e) =>
                    setFormData({ ...formData, take_profit_pct: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="initial_balance">Initial Balance (USDT)</Label>
                <Input
                  id="initial_balance"
                  type="number"
                  min="0.01"
                  step="any"
                  value={formData.initial_balance}
                  onChange={(e) =>
                    setFormData({ ...formData, initial_balance: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="leverage">Leverage</Label>
                <Input
                  id="leverage"
                  type="number"
                  min="0.01"
                  step="any"
                  value={formData.leverage}
                  onChange={(e) =>
                    setFormData({ ...formData, leverage: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="max_margin_utilization">Max Margin Utilization</Label>
                <Input
                  id="max_margin_utilization"
                  type="number"
                  min="0.01"
                  max="1"
                  step="any"
                  value={formData.max_margin_utilization}
                  onChange={(e) =>
                    setFormData({
                      ...formData,
                      max_margin_utilization: Number(e.currentTarget.value),
                    })
                  }
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Strategy</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label>Strategy</Label>
                <Input value="SMA Crossover" readOnly />
              </div>
              <div className="space-y-2">
                <Label htmlFor="fast_window">Fast SMA Window</Label>
                <Input
                  id="fast_window"
                  type="number"
                  min="1"
                  step="1"
                  value={formData.fast_window}
                  onChange={(e) =>
                    setFormData({ ...formData, fast_window: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="slow_window">Slow SMA Window</Label>
                <Input
                  id="slow_window"
                  type="number"
                  min="2"
                  step="1"
                  value={formData.slow_window}
                  onChange={(e) =>
                    setFormData({ ...formData, slow_window: Number(e.currentTarget.value) })
                  }
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Execution Costs</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="taker_fee_rate">Taker Fee Rate</Label>
                <Input
                  id="taker_fee_rate"
                  type="number"
                  min="0"
                  step="any"
                  value={formData.taker_fee_rate}
                  onChange={(e) =>
                    setFormData({ ...formData, taker_fee_rate: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="slippage_rate">Slippage Rate</Label>
                <Input
                  id="slippage_rate"
                  type="number"
                  min="0"
                  step="any"
                  value={formData.slippage_rate}
                  onChange={(e) =>
                    setFormData({ ...formData, slippage_rate: Number(e.currentTarget.value) })
                  }
                />
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
                <p className="text-xs text-slate-400">
                  Costs are expressed as decimal rates. For example, 0.0004 is 0.04%.
                </p>
              </div>
            </CardContent>
          </Card>
        </div>

        <Button
          type="submit"
          disabled={isLoading || datasetsLoading || !selectedDataset}
          className="w-full md:w-auto"
        >
          {isLoading ? 'Running backtest...' : 'Run Backtest'}
        </Button>
      </form>

      {error && (
        <div className="rounded-lg border border-rose-500/20 bg-rose-500/5 p-4">
          <h3 className="text-sm font-medium text-rose-400">Backtest Error</h3>
          <p className="mt-1 break-words text-sm text-rose-400/80">{error}</p>
        </div>
      )}

      {result && (
        <Card className="border-emerald-500/20">
          <CardHeader>
            <CardTitle className="text-emerald-400">Backtest Completed</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
              <div>
                <p className="text-xs text-slate-500">Net PnL</p>
                <p className="text-lg font-mono text-slate-100">
                  {metric('total_net_pnl')}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Return (%)</p>
                <p className="text-lg font-mono text-slate-100">
                  {metric('total_return_pct')}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Closed Trades</p>
                <p className="text-lg font-mono text-slate-100">
                  {metric('closed_trades')}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Profit Factor</p>
                <p className="text-lg font-mono text-slate-100">
                  {metric('profit_factor')}
                </p>
              </div>
            </div>

            <div className="flex flex-col gap-2 border-t border-slate-800 pt-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-xs text-slate-500">Run ID</p>
                <p className="break-all font-mono text-xs text-slate-300">
                  {result.run_id}
                </p>
              </div>
              <Link
                to={`/runs/${result.run_id}`}
                className="text-sm font-medium text-blue-400 hover:text-blue-300"
              >
                Open Run Details ?
              </Link>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
