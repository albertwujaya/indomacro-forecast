"""FastAPI application for IndoMacro Forecast."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Dict, List, Optional

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.config import TEMPLATE_CSV, WORLD_BANK_COUNTRY
from app.data.fx_live import get_live_usd_idr
from app.data.processor import generate_future_periods
from app.data.store import StoredDataset, dataset_store
from app.forecasting.backtest import WalkForwardSummary, run_walk_forward_backtest
from app.forecasting.models import MODEL_REGISTRY, run_model_forecast
from app.forecasting.simulator import SCENARIO_PRESETS, run_macro_simulation
from app.schemas import (
    BacktestResponse,
    CorrelationResponse,
    DataResponse,
    ForecastPoint,
    ForecastResponse,
    HealthResponse,
    IndicatorMeta,
    LiveFxSpotResponse,
    OverviewKPI,
    OverviewResponse,
    RefreshResponse,
    SimulationRequest,
    SimulationResponse,
    UploadValidationReport,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    dataset_store.initialize()
    yield


app = FastAPI(
    title="IndoMacro Forecast API",
    description=(
        "Production macroeconomic analytics, time-series forecasting, walk-forward backtesting, "
        "and multivariate What-If scenario simulation for Indonesia (IDN)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_dataset_or_404(dataset_id: str) -> StoredDataset:
    try:
        return dataset_store.get(dataset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _get_indicator_meta_or_404(ds: StoredDataset, indicator: str) -> IndicatorMeta:
    for meta in ds.indicator_metadata():
        if meta.key == indicator:
            return meta
    available = [m.key for m in ds.indicator_metadata()]
    raise HTTPException(
        status_code=404,
        detail=f"Indicator '{indicator}' not found in dataset '{ds.dataset_id}'. Available: {available}",
    )


def _get_cached_backtest(ds: StoredDataset, indicator: str) -> WalkForwardSummary:
    cache_key = f"backtest_v{ds.version}_{indicator}"
    if cache_key not in ds.cache:
        ds.cache[cache_key] = run_walk_forward_backtest(
            df=ds.df,
            target_col=indicator,
            frequency=ds.frequency,
        )
    return ds.cache[cache_key]


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    default_ds = dataset_store.get("default")
    return HealthResponse(
        status="ok",
        country=WORLD_BANK_COUNTRY,
        default_source=default_ds.source,
        last_updated=default_ds.last_updated,
        datasets=dataset_store.list_summaries(),
    )


@app.get("/api/indicators", response_model=List[IndicatorMeta])
def get_indicators(dataset_id: str = Query(default="default")) -> List[IndicatorMeta]:
    ds = _get_dataset_or_404(dataset_id)
    return ds.indicator_metadata()


@app.get("/api/data", response_model=DataResponse)
def get_data(dataset_id: str = Query(default="default")) -> DataResponse:
    ds = _get_dataset_or_404(dataset_id)
    records = ds.df.to_dict(orient="records")
    for row in records:
        for k, v in list(row.items()):
            if k != "period" and isinstance(v, (float, np.floating)):
                row[k] = round(float(v), 4)
    return DataResponse(
        dataset=ds.summary,
        indicators=ds.indicator_metadata(),
        records=records,
        imputation_log=ds.imputation_log,
        methodology_note=(
            "Missing observations are imputed transparently: interior gaps use linear temporal interpolation; "
            "leading gaps use backward fill; trailing publication lags use forward fill. All imputed cells are audited."
        ),
    )


@app.post("/api/data/refresh", response_model=RefreshResponse)
def refresh_data() -> RefreshResponse:
    ds, used_live = dataset_store.refresh_default()
    return RefreshResponse(
        status="refreshed" if used_live else "fallback_used",
        source=ds.source,
        message=(
            "Successfully refreshed Indonesian macroeconomic indicators from World Bank Open Data API."
            if used_live
            else "World Bank API unreachable; loaded bundled offline historical Indonesia snapshot."
        ),
        last_updated=ds.last_updated,
        row_count=ds.summary.row_count,
        start_period=ds.summary.start_period,
        end_period=ds.summary.end_period,
        imputation_count=len(ds.imputation_log),
    )


@app.post("/api/data/upload", response_model=UploadValidationReport)
async def upload_custom_csv(
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
) -> UploadValidationReport:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are accepted.")
    raw_bytes = await file.read()
    try:
        ds, warnings = dataset_store.register_upload(raw_bytes, file.filename, display_name=name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return UploadValidationReport(
        dataset=ds.summary,
        detected_columns=[c for c in ds.df.columns if c != "period"],
        imputation_count=len(ds.imputation_log),
        imputation_log=ds.imputation_log,
        warnings=warnings,
    )


@app.get("/api/data/template")
def download_csv_template():
    if not TEMPLATE_CSV.exists():
        raise HTTPException(status_code=404, detail="Sample BPS/BI template CSV not found.")
    return FileResponse(
        path=TEMPLATE_CSV,
        filename="indomacro_bps_bi_template.csv",
        media_type="text/csv",
    )


@app.get("/api/overview", response_model=OverviewResponse)
def get_overview(dataset_id: str = Query(default="default")) -> OverviewResponse:
    ds = _get_dataset_or_404(dataset_id)
    cache_key = f"overview_v{ds.version}"
    if cache_key in ds.cache:
        return ds.cache[cache_key]

    metas = ds.indicator_metadata()
    kpis: List[OverviewKPI] = []
    next_period = generate_future_periods(str(ds.df["period"].iloc[-1]), ds.frequency, 1)[0]

    for meta in metas[:6]:
        bt = _get_cached_backtest(ds, meta.key)
        best_metric = bt.metrics[0]
        fc = run_model_forecast(
            train_df=ds.df,
            target_col=meta.key,
            model_id=bt.best_model_id,
            horizon=1,
            frequency=ds.frequency,
        )
        latest_val = float(meta.latest_value or 0.0)
        next_val = round(float(fc.point[0]), 4)
        kpis.append(
            OverviewKPI(
                indicator=meta,
                latest_period=str(meta.latest_period),
                latest_actual=round(latest_val, 4),
                next_period=next_period,
                next_forecast=next_val,
                next_lower_80=round(float(fc.lower_80[0]), 4),
                next_upper_80=round(float(fc.upper_80[0]), 4),
                yoy_delta=meta.yoy_delta,
                forecast_delta=round(next_val - latest_val, 4),
                best_model_id=best_metric.model_id,
                best_model_name=best_metric.model_name,
                best_model_mape=best_metric.mape,
                best_model_rmse=best_metric.rmse,
            )
        )

    resp = OverviewResponse(
        dataset=ds.summary,
        kpis=kpis,
        last_updated=ds.last_updated,
    )
    ds.cache[cache_key] = resp
    return resp


@app.get("/api/forecast", response_model=ForecastResponse)
def get_forecast(
    indicator: str = Query(default="gdp_growth"),
    horizon: int = Query(default=5, ge=1, le=5),
    model: str = Query(default="best"),
    dataset_id: str = Query(default="default"),
) -> ForecastResponse:
    ds = _get_dataset_or_404(dataset_id)
    meta = _get_indicator_meta_or_404(ds, indicator)

    if model not in {"best", *MODEL_REGISTRY.keys()}:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid model '{model}'. Allowed values: best, sarimax, ets, ml_lag.",
        )

    bt = _get_cached_backtest(ds, indicator)
    selected_model = bt.best_model_id if model == "best" else model

    fc_cache_key = f"fc_v{ds.version}_{indicator}_{selected_model}_{horizon}"
    if fc_cache_key not in ds.cache:
        ds.cache[fc_cache_key] = run_model_forecast(
            train_df=ds.df,
            target_col=indicator,
            model_id=selected_model,
            horizon=horizon,
            frequency=ds.frequency,
        )
    fc = ds.cache[fc_cache_key]

    series: List[ForecastPoint] = []
    for idx in range(len(ds.df)):
        val = round(float(ds.df[indicator].iloc[idx]), 4)
        is_last = idx == len(ds.df) - 1
        series.append(
            ForecastPoint(
                period=str(ds.df["period"].iloc[idx]),
                actual=val,
                # Anchor forecast line & bands cleanly on the final observed point
                forecast=val if is_last else None,
                lower_80=val if is_last else None,
                upper_80=val if is_last else None,
                lower_95=val if is_last else None,
                upper_95=val if is_last else None,
            )
        )

    future_periods = generate_future_periods(str(ds.df["period"].iloc[-1]), ds.frequency, horizon)
    for step, period_label in enumerate(future_periods):
        series.append(
            ForecastPoint(
                period=period_label,
                actual=None,
                forecast=round(float(fc.point[step]), 4),
                lower_80=round(float(fc.lower_80[step]), 4),
                upper_80=round(float(fc.upper_80[step]), 4),
                lower_95=round(float(fc.lower_95[step]), 4),
                upper_95=round(float(fc.upper_95[step]), 4),
            )
        )

    return ForecastResponse(
        dataset_id=ds.dataset_id,
        frequency=ds.frequency,
        indicator=meta,
        requested_model=model,
        selected_model=selected_model,
        selected_model_name=MODEL_REGISTRY[selected_model],
        horizon=horizon,
        series=series,
        metrics=bt.metrics,
        uncertainty_method=fc.uncertainty_method,
        exogenous_features_used=fc.exogenous_features,
    )


@app.get("/api/backtest", response_model=BacktestResponse)
def get_backtest(
    indicator: str = Query(default="gdp_growth"),
    dataset_id: str = Query(default="default"),
) -> BacktestResponse:
    ds = _get_dataset_or_404(dataset_id)
    meta = _get_indicator_meta_or_404(ds, indicator)
    bt = _get_cached_backtest(ds, indicator)
    return BacktestResponse(
        dataset_id=ds.dataset_id,
        indicator=meta,
        validation_method=bt.validation_method,
        min_train_size=bt.min_train_size,
        test_window_size=bt.test_window_size,
        best_model_id=bt.best_model_id,
        metrics=bt.metrics,
        series=bt.series,
    )


@app.get("/api/correlations", response_model=CorrelationResponse)
def get_correlations(dataset_id: str = Query(default="default")) -> CorrelationResponse:
    ds = _get_dataset_or_404(dataset_id)
    metas = ds.indicator_metadata()
    cols = [m.key for m in metas]
    corr_df = ds.df[cols].astype(float).corr()
    matrix: List[List[Optional[float]]] = []
    for r in cols:
        row_vals: List[Optional[float]] = []
        for c in cols:
            val = corr_df.loc[r, c]
            row_vals.append(round(float(val), 3) if np.isfinite(val) else None)
        matrix.append(row_vals)

    return CorrelationResponse(
        dataset_id=ds.dataset_id,
        indicators=metas,
        matrix=matrix,
        sample_size=int(len(ds.df)),
    )


@app.get("/api/simulate/presets")
def get_simulation_presets() -> Dict[str, Dict[str, float]]:
    return SCENARIO_PRESETS


@app.post("/api/simulate", response_model=SimulationResponse)
def post_simulate(request: SimulationRequest) -> SimulationResponse:
    ds = _get_dataset_or_404(request.dataset_id)
    return run_macro_simulation(ds.df, request, frequency=ds.frequency)


@app.get("/api/fx/live", response_model=LiveFxSpotResponse)
def get_live_fx(force: bool = Query(default=False)) -> LiveFxSpotResponse:
    default_ds = dataset_store.get("default")
    wb_period: Optional[str] = None
    wb_rate: Optional[float] = None
    if "exchange_rate" in default_ds.df.columns and len(default_ds.df) > 0:
        wb_period = str(default_ds.df["period"].iloc[-1])
        wb_rate = float(default_ds.df["exchange_rate"].iloc[-1])
    return get_live_usd_idr(
        wb_latest_period=wb_period,
        wb_latest_rate=wb_rate,
        force_refresh=force,
    )
