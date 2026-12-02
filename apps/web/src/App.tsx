import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { Layout } from '@/components/layout/Layout';
import { OverviewPage } from '@/components/pages/Overview';
import { ResearchRunsPage } from '@/components/pages/ResearchRuns';
import { RunBacktestPage } from '@/components/pages/RunBacktest';
import { CompareExperimentsPage } from '@/components/pages/CompareExperiments';
import { MarketDataPage } from '@/components/pages/MarketData';
import { RunDetailPage } from '@/components/pages/RunDetail';
import { ErrorBoundary } from '@/components/ErrorBoundary';

export function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/runs" element={<ResearchRunsPage />} />
            <Route path="/runs/:runId" element={<RunDetailPage />} />
            <Route path="/backtest" element={<RunBacktestPage />} />
            <Route path="/compare" element={<CompareExperimentsPage />} />
            <Route path="/market-data" element={<MarketDataPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  );
}
