export type Frequency = 'annual' | 'quarterly' | 'monthly';

export interface ImputationRecord {
  indicator: string;
  period: string;
  method: string;
  imputed_value: number;
}

export interface IndicatorMeta {
  key: string;
  wb_code: string | null;
  name: string;
  short_name: string;
  unit: string;
  category: string;
  description: string;
  decimals: number;
  higher_is_better: boolean;
  latest_period: string | null;
  latest_value: number | null;
  yoy_delta: number | null;
  min_value: number | null;
  max_value: number | null;
  observations: number;
}

export interface DatasetSummary {
  dataset_id: string;
  name: string;
  source: string;
  frequency: Frequency;
  start_period: string;
  end_period: string;
  row_count: number;
  indicator_count: number;
  last_updated: string;
  is_custom: boolean;
}

export interface HealthResponse {
  status: 'ok';
  country: string;
  default_source: string;
  last_updated: string;
  datasets: DatasetSummary[];
}

export interface DataResponse {
  dataset: DatasetSummary;
  indicators: IndicatorMeta[];
  records: Record<string, string | number>[];
  imputation_log: ImputationRecord[];
  methodology_note: string;
}

export interface RefreshResponse {
  status: 'refreshed' | 'fallback_used';
  source: string;
  message: string;
  last_updated: string;
  row_count: number;
  start_period: string;
  end_period: string;
  imputation_count: number;
}

export interface UploadValidationReport {
  dataset: DatasetSummary;
  detected_columns: string[];
  imputation_count: number;
  imputation_log: ImputationRecord[];
  warnings: string[];
}

export interface ForecastPoint {
  period: string;
  actual: number | null;
  forecast: number | null;
  lower_80: number | null;
  upper_80: number | null;
  lower_95: number | null;
  upper_95: number | null;
}

export interface ModelMetrics {
  model_id: string;
  model_name: string;
  mae: number;
  rmse: number;
  mape: number | null;
  directional_accuracy: number | null;
  test_points: number;
  notes: string;
}

export interface ForecastResponse {
  dataset_id: string;
  frequency: Frequency;
  indicator: IndicatorMeta;
  requested_model: string;
  selected_model: string;
  selected_model_name: string;
  horizon: number;
  series: ForecastPoint[];
  metrics: ModelMetrics[];
  uncertainty_method: string;
  exogenous_features_used: string[];
}

export interface BacktestPoint {
  period: string;
  actual: number;
  predictions: Record<string, number | null>;
}

export interface BacktestResponse {
  dataset_id: string;
  indicator: IndicatorMeta;
  validation_method: string;
  min_train_size: number;
  test_window_size: number;
  best_model_id: string;
  metrics: ModelMetrics[];
  series: BacktestPoint[];
}

export interface CorrelationResponse {
  dataset_id: string;
  indicators: IndicatorMeta[];
  matrix: (number | null)[][];
  sample_size: number;
}

export interface OverviewKPI {
  indicator: IndicatorMeta;
  latest_period: string;
  latest_actual: number;
  next_period: string;
  next_forecast: number;
  next_lower_80: number;
  next_upper_80: number;
  yoy_delta: number | null;
  forecast_delta: number;
  best_model_id: string;
  best_model_name: string;
  best_model_mape: number | null;
  best_model_rmse: number;
}

export interface OverviewResponse {
  dataset: DatasetSummary;
  kpis: OverviewKPI[];
  last_updated: string;
}

export interface SimulationRequest {
  dataset_id: string;
  horizon: number;
  preset?: string | null;
  exchange_rate_shock_pct: number;
  inflation_shock_pp: number;
  export_shock_pp: number;
  fdi_shock_pp: number;
}

export interface SimulationTrajectoryPoint {
  period: string;
  is_forecast: boolean;
  baseline: number;
  simulated: number;
  delta: number;
  sim_lower_80: number | null;
  sim_upper_80: number | null;
}

export interface SimulationIndicatorResult {
  indicator_key: string;
  indicator_name: string;
  unit: string;
  avg_delta: number;
  terminal_delta: number;
  series: SimulationTrajectoryPoint[];
}

export interface SimulationResponse {
  dataset_id: string;
  horizon: number;
  model_used: string;
  preset: string | null;
  applied_shocks: Record<string, number>;
  narrative: string;
  results: SimulationIndicatorResult[];
}

export interface FxSpotPoint {
  date: string;
  rate: number;
}

export interface LiveFxSpotResponse {
  pair: string;
  spot_rate: number;
  as_of_date: string;
  fetched_at: string;
  source: string;
  is_cached_fallback: boolean;
  ytd_year: number;
  ytd_average: number | null;
  ytd_observations: number;
  change_30d_pct: number | null;
  wb_latest_period: string | null;
  wb_latest_annual_avg: number | null;
  spread_vs_wb_idr: number | null;
  spread_vs_wb_pct: number | null;
  recent_history: FxSpotPoint[];
}
