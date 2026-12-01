import { useEffect, useState } from 'react';
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from '@/components/ui/Table';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { apiClient } from '@/lib/api';
import { DatasetListResponse } from '@/api/types';

export function MarketDataPage() {
  const [datasets, setDatasets] = useState<DatasetListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient.datasets().then((data) => {
      setDatasets(data);
      setLoading(false);
    }).catch((err) => {
      setError(err.message);
      setLoading(false);
    });
  }, []);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <div className="w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin" />
        <p className="mt-4 text-sm text-slate-400">Loading datasets...</p>
      </div>
  );
  }

  if (error || !datasets) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <h2 className="text-lg font-medium text-slate-200 mb-2">Error loading datasets</h2>
        <p className="text-sm text-slate-400">{error ?? "No dataset data returned by API."}</p>
      </div>
    );
  }

  const ohlcvDatasets = datasets.datasets.filter((d) => d.data_type === 'ohlcv');
  const fundingDatasets = datasets.datasets.filter((d) => d.data_type === 'funding_rate');

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Market Data</h1>
          <p className="text-sm text-slate-400">
            Registered datasets available for backtesting
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>OHLCV Datasets ({ohlcvDatasets.length})</CardTitle>
          </CardHeader>
          <CardContent>
            {ohlcvDatasets.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-8 text-center text-slate-400">
                No OHLCV datasets registered
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHeaderCell>Dataset ID</TableHeaderCell>
                      <TableHeaderCell>Symbol</TableHeaderCell>
                      <TableHeaderCell>Timeframe</TableHeaderCell>
                      <TableHeaderCell>Rows</TableHeaderCell>
                      <TableHeaderCell>Range</TableHeaderCell>
                      <TableHeaderCell>Created</TableHeaderCell>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {ohlcvDatasets.map((d) => (
                      <TableRow key={d.dataset_id}>
                        <TableCell className="text-sm font-mono text-slate-300 truncate max-w-[200px]">{d.dataset_id}</TableCell>
                        <TableCell className="text-sm text-slate-300">{d.symbol}</TableCell>
                        <TableCell className="text-sm text-slate-300">{d.tf_minutes}m</TableCell>
                        <TableCell className="text-sm text-slate-300">{d.row_count}</TableCell>
                        <TableCell className="text-sm text-slate-300 truncate">
                          {d.first_timestamp_utc} → {d.last_timestamp_utc}
                        </TableCell>
                        <TableCell className="text-sm text-slate-300">{d.created_utc}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Funding Datasets ({fundingDatasets.length})</CardTitle>
          </CardHeader>
          <CardContent>
            {fundingDatasets.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-8 text-center text-slate-400">
                No funding datasets registered
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHeaderCell>Dataset ID</TableHeaderCell>
                      <TableHeaderCell>Symbol</TableHeaderCell>
                      <TableHeaderCell>Rows</TableHeaderCell>
                      <TableHeaderCell>Range</TableHeaderCell>
                      <TableHeaderCell>Created</TableHeaderCell>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {fundingDatasets.map((d) => (
                      <TableRow key={d.dataset_id}>
                        <TableCell className="text-sm font-mono text-slate-300 truncate max-w-[200px]">{d.dataset_id}</TableCell>
                        <TableCell className="text-sm text-slate-300">{d.symbol}</TableCell>
                        <TableCell className="text-sm text-slate-300">{d.row_count}</TableCell>
                        <TableCell className="text-sm text-slate-300 truncate">
                          {d.first_timestamp_utc} → {d.last_timestamp_utc}
                        </TableCell>
                        <TableCell className="text-sm text-slate-300">{d.created_utc}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
