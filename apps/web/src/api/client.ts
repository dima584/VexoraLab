import type {
  BacktestRequest,
  BacktestResponse,
  ComparisonResponse,
  DatasetListResponse,
  HealthResponse,
  OverviewResponse,
  RunDetailResponse,
  RunListResponse,
  WalkForwardRequest,
  WalkForwardResponse,
} from './types';

const API_BASE = import.meta.env.VITE_API_BASE || '/api';

class ApiClient {
  private base: string;

  constructor(base: string) {
    this.base = base;
  }

  private async request<T>(path: string, options?: RequestInit): Promise<T> {
    const res = await fetch(`${this.base}${path}`, {
      headers: {
        'Content-Type': 'application/json',
        ...options?.headers,
      },
      ...options,
    });

    if (!res.ok) {
      const text = await res.text().catch(() => '');
      throw new Error(text || `Request failed: ${res.status}`);
    }

    return res.json();
  }

  async health(): Promise<HealthResponse> {
    return this.request<HealthResponse>('/health');
  }

  async overview(): Promise<OverviewResponse> {
    return this.request<OverviewResponse>('/overview');
  }

  async datasets(): Promise<DatasetListResponse> {
    return this.request<DatasetListResponse>('/datasets');
  }

  async runs(params?: {
    run_type?: string;
    symbol?: string;
    strategy?: string;
    ohlcv_dataset_id?: string;
    funding_dataset_id?: string;
    created_after?: string;
    created_before?: string;
    limit?: number;
    offset?: number;
  }): Promise<RunListResponse> {
    const qs = new URLSearchParams();
    if (params?.run_type) qs.set('run_type', params.run_type);
    if (params?.symbol) qs.set('symbol', params.symbol);
    if (params?.strategy) qs.set('strategy', params.strategy);
    if (params?.ohlcv_dataset_id) qs.set('ohlcv_dataset_id', params.ohlcv_dataset_id);
    if (params?.funding_dataset_id) qs.set('funding_dataset_id', params.funding_dataset_id);
    if (params?.created_after) qs.set('created_after', params.created_after);
    if (params?.created_before) qs.set('created_before', params.created_before);
    if (params?.limit !== undefined) qs.set('limit', String(params.limit));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));

    const query = qs.toString();
    return this.request<RunListResponse>(`/runs${query ? '?' + query : ''}`);
  }

  async runDetail(runId: string): Promise<RunDetailResponse> {
    return this.request<RunDetailResponse>(`/runs/${runId}`);
  }

  async compare(runIds: string[]): Promise<ComparisonResponse> {
    return this.request<ComparisonResponse>('/runs/compare', {
      method: 'POST',
      body: JSON.stringify({ run_ids: runIds }),
    });
  }

  async backtest(req: BacktestRequest): Promise<BacktestResponse> {
    return this.request<BacktestResponse>('/runs/backtest', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  }

  async walkForward(req: WalkForwardRequest): Promise<WalkForwardResponse> {
    return this.request<WalkForwardResponse>('/runs/walk-forward', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  }
}

export function createClient(base?: string) {
  return new ApiClient(base || API_BASE);
}

// Re-export types
export type * from './types';
