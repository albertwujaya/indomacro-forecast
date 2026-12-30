"""Pydantic v2 API schemas for IndoMacro Forecast."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ImputationRecord(BaseModel):
    indicator: str
    period: str
    method: str
    imputed_value: float


class IndicatorMeta(BaseModel):
    key: str
    wb_code: Optional[str] = None
    name: str
    short_name: str
    unit: str
    category: str
    description: str
    decimals: int = 2
    higher_is_better: bool = True
    latest_period: Optional[str] = None
    latest_value: Optional[float] = None
    yoy_delta: Optional[float] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    observations: int = 0


class DatasetSummary(BaseModel):
    dataset_id: str
    name: str
    source: str
    frequency: Literal["annual", "quarterly", "monthly"]
    start_period: str
    end_period: str
    row_count: int
    indicator_count: int
    last_updated: str
    is_custom: bool = False


class HealthResponse(BaseModel):
    status: Literal["ok"]
    country: str
    default_source: str
    last_updated: str
    datasets: List[DatasetSummary]


class DataResponse(BaseModel):
    dataset: DatasetSummary
    indicators: List[IndicatorMeta]
    records: List[Dict[str, Any]]
    imputation_log: List[ImputationRecord]
    methodology_note: str


class RefreshResponse(BaseModel):
    status: Literal["refreshed", "fallback_used"]
    source: str
    message: str
    last_updated: str
    row_count: int
    start_period: str
    end_period: str
    imputation_count: int


class UploadValidationReport(BaseModel):
    dataset: DatasetSummary
    detected_columns: List[str]
    imputation_count: int
    imputation_log: List[ImputationRecord]
    warnings: List[str] = Field(default_factory=list)


class ForecastPoint(BaseModel):
    period: str
    actual: Optional[float] = None
    forecast: Optional[float] = None
    lower_80: Optional[float] = None
    upper_80: Optional[float] = None
    lower_95: Optional[float] = None
    upper_95: Optional[float] = None


class ModelMetrics(BaseModel):
    model_id: str
    model_name: str
    mae: float
    rmse: float
    mape: Optional[float] = None
    directional_accuracy: Optional[float] = None
    test_points: int
    notes: str


class ForecastResponse(BaseModel):
    dataset_id: str
    frequency: Literal["annual", "quarterly", "monthly"]
    indicator: IndicatorMeta
    requested_model: str
    selected_model: str
    selected_model_name: str
    horizon: int
    series: List[ForecastPoint]
    metrics: List[ModelMetrics]
    uncertainty_method: str
    exogenous_features_used: List[str] = Field(default_factory=list)


class BacktestPoint(BaseModel):
    period: str
    actual: float
    predictions: Dict[str, Optional[float]]


class BacktestResponse(BaseModel):
    dataset_id: str
    indicator: IndicatorMeta
    validation_method: str
    min_train_size: int
    test_window_size: int
    best_model_id: str
    metrics: List[ModelMetrics]
    series: List[BacktestPoint]


class CorrelationResponse(BaseModel):
    dataset_id: str
    indicators: List[IndicatorMeta]
    matrix: List[List[Optional[float]]]
    sample_size: int


class OverviewKPI(BaseModel):
    indicator: IndicatorMeta
    latest_period: str
    latest_actual: float
    next_period: str
    next_forecast: float
    next_lower_80: float
    next_upper_80: float
    yoy_delta: Optional[float] = None
    forecast_delta: float
    best_model_id: str
    best_model_name: str
    best_model_mape: Optional[float] = None
    best_model_rmse: float


class OverviewResponse(BaseModel):
    dataset: DatasetSummary
    kpis: List[OverviewKPI]
    last_updated: str


class SimulationRequest(BaseModel):
    dataset_id: str = "default"
    horizon: int = Field(default=5, ge=1, le=5)
    preset: Optional[str] = None
    exchange_rate_shock_pct: float = Field(
        default=0.0,
        ge=-30.0,
        le=50.0,
        description="Percentage shock to USD/IDR exchange rate (+ means Rupiah depreciation, - means appreciation).",
    )
    inflation_shock_pp: float = Field(
        default=0.0,
        ge=-5.0,
        le=10.0,
        description="Exogenous inflation shock in percentage points.",
    )
    export_shock_pp: float = Field(
        default=0.0,
        ge=-10.0,
        le=10.0,
        description="Exogenous exports (% of GDP) shock in percentage points.",
    )
    fdi_shock_pp: float = Field(
        default=0.0,
        ge=-3.0,
        le=5.0,
        description="Exogenous FDI net inflows (% of GDP) shock in percentage points.",
    )


class SimulationTrajectoryPoint(BaseModel):
    period: str
    is_forecast: bool
    baseline: float
    simulated: float
    delta: float
    sim_lower_80: Optional[float] = None
    sim_upper_80: Optional[float] = None


class SimulationIndicatorResult(BaseModel):
    indicator_key: str
    indicator_name: str
    unit: str
    avg_delta: float
    terminal_delta: float
    series: List[SimulationTrajectoryPoint]


class SimulationResponse(BaseModel):
    dataset_id: str
    horizon: int
    model_used: str
    preset: Optional[str] = None
    applied_shocks: Dict[str, float]
    narrative: str
    results: List[SimulationIndicatorResult]


class FxSpotPoint(BaseModel):
    date: str
    rate: float


class LiveFxSpotResponse(BaseModel):
    pair: str = "USD/IDR"
    spot_rate: float
    as_of_date: str
    fetched_at: str
    source: str
    is_cached_fallback: bool = False
    ytd_year: int
    ytd_average: Optional[float] = None
    ytd_observations: int = 0
    change_30d_pct: Optional[float] = None
    wb_latest_period: Optional[str] = None
    wb_latest_annual_avg: Optional[float] = None
    spread_vs_wb_idr: Optional[float] = None
    spread_vs_wb_pct: Optional[float] = None
    recent_history: List[FxSpotPoint] = Field(default_factory=list)
