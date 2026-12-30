import type {
  BacktestResponse,
  CorrelationResponse,
  DataResponse,
  ForecastResponse,
  HealthResponse,
  IndicatorMeta,
  LiveFxSpotResponse,
  OverviewResponse,
  RefreshResponse,
  SimulationRequest,
  SimulationResponse,
  UploadValidationReport,
} from '../types/macro';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const payload = await res.json();
      if (typeof payload?.detail === 'string') {
        detail = payload.detail;
      } else if (Array.isArray(payload?.detail) && payload.detail[0]?.msg) {
        detail = payload.detail[0].msg;
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<HealthResponse>('/api/health'),

  getIndicators: (datasetId = 'default') =>
    requestJson<IndicatorMeta[]>(`/api/indicators?dataset_id=${encodeURIComponent(datasetId)}`),

  getData: (datasetId = 'default') =>
    requestJson<DataResponse>(`/api/data?dataset_id=${encodeURIComponent(datasetId)}`),

  refreshData: () => requestJson<RefreshResponse>('/api/data/refresh', { method: 'POST' }),

  uploadCsv: (file: File, name?: string) => {
    const form = new FormData();
    form.append('file', file);
    if (name && name.trim()) {
      form.append('name', name.trim());
    }
    return requestJson<UploadValidationReport>('/api/data/upload', {
      method: 'POST',
      body: form,
    });
  },

  templateUrl: () => `${API_BASE}/api/data/template`,

  getOverview: (datasetId = 'default') =>
    requestJson<OverviewResponse>(`/api/overview?dataset_id=${encodeURIComponent(datasetId)}`),

  getForecast: (params: {
    indicator: string;
    horizon: number;
    model: string;
    datasetId?: string;
  }) => {
    const q = new URLSearchParams({
      indicator: params.indicator,
      horizon: String(params.horizon),
      model: params.model,
      dataset_id: params.datasetId ?? 'default',
    });
    return requestJson<ForecastResponse>(`/api/forecast?${q.toString()}`);
  },

  getBacktest: (indicator: string, datasetId = 'default') => {
    const q = new URLSearchParams({
      indicator,
      dataset_id: datasetId,
    });
    return requestJson<BacktestResponse>(`/api/backtest?${q.toString()}`);
  },

  getCorrelations: (datasetId = 'default') =>
    requestJson<CorrelationResponse>(`/api/correlations?dataset_id=${encodeURIComponent(datasetId)}`),

  simulate: (payload: SimulationRequest) =>
    requestJson<SimulationResponse>('/api/simulate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getLiveFx: (force = false) =>
    requestJson<LiveFxSpotResponse>(`/api/fx/live?force=${force ? 'true' : 'false'}`),
};
