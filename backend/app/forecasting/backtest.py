"""Strictly chronological expanding-window (walk-forward) backtesting engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from app.data.processor import Frequency
from app.forecasting.models import MODEL_REGISTRY, run_model_forecast
from app.schemas import BacktestPoint, ModelMetrics


@dataclass
class WalkForwardSummary:
    validation_method: str
    min_train_size: int
    test_window_size: int
    best_model_id: str
    metrics: List[ModelMetrics]
    series: List[BacktestPoint]


def compute_error_metrics(
    actuals: np.ndarray,
    predictions: np.ndarray,
    prev_actuals: np.ndarray,
    model_id: str,
    notes: str,
) -> ModelMetrics:
    """Compute MAE, RMSE, MAPE, and directional accuracy on holdout predictions."""
    errors = actuals - predictions
    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(errors**2)))

    # Exclude near-zero actuals when computing MAPE to avoid division-by-zero distortion
    nonzero_mask = np.abs(actuals) > 0.15
    if np.any(nonzero_mask):
        mape = float(np.mean(np.abs(errors[nonzero_mask] / actuals[nonzero_mask])) * 100.0)
    else:
        mape = None

    actual_dir = np.sign(actuals - prev_actuals)
    pred_dir = np.sign(predictions - prev_actuals)
    valid_dir = actual_dir != 0
    if np.any(valid_dir):
        dir_acc = float(np.mean(actual_dir[valid_dir] == pred_dir[valid_dir]) * 100.0)
    else:
        dir_acc = None

    return ModelMetrics(
        model_id=model_id,
        model_name=MODEL_REGISTRY[model_id],
        mae=round(mae, 4),
        rmse=round(rmse, 4),
        mape=round(mape, 2) if mape is not None else None,
        directional_accuracy=round(dir_acc, 1) if dir_acc is not None else None,
        test_points=int(len(actuals)),
        notes=notes,
    )


def run_walk_forward_backtest(
    df: pd.DataFrame,
    target_col: str,
    frequency: Frequency = "annual",
    test_size: Optional[int] = None,
) -> WalkForwardSummary:
    """
    Run strictly chronological expanding-window walk-forward validation.

    At each evaluation origin `t`, models ONLY receive `df.iloc[:t]` (strictly before `t`),
    guaranteeing zero future data leakage.
    """
    n = len(df)
    if n < 8:
        raise ValueError(f"Need at least 8 observations for walk-forward validation (got {n}).")

    if test_size is None:
        # Hold out final 8 periods for standard datasets (or ~25% for shorter custom uploads)
        k = min(8, max(3, n // 4))
    else:
        k = min(test_size, n - 5)

    start_idx = n - k
    model_ids = ["sarimax", "ets", "ml_lag"]
    preds_by_model: Dict[str, List[float]] = {m: [] for m in model_ids}
    notes_by_model: Dict[str, str] = {}
    actuals: List[float] = []
    prev_actuals: List[float] = []
    periods: List[str] = []

    for origin in range(start_idx, n):
        # STRICT TEMPORAL ISOLATION: only rows [0 .. origin-1] are visible to any model
        train_slice = df.iloc[:origin].copy().reset_index(drop=True)
        actual_val = float(df[target_col].iloc[origin])
        prev_val = float(df[target_col].iloc[origin - 1])
        period_label = str(df["period"].iloc[origin])

        actuals.append(actual_val)
        prev_actuals.append(prev_val)
        periods.append(period_label)

        for m_id in model_ids:
            fc = run_model_forecast(
                train_df=train_slice,
                target_col=target_col,
                model_id=m_id,
                horizon=1,
                frequency=frequency,
                fast_mode=True,
            )
            preds_by_model[m_id].append(float(fc.point[0]))
            notes_by_model[m_id] = fc.notes

    actual_arr = np.asarray(actuals, dtype=float)
    prev_arr = np.asarray(prev_actuals, dtype=float)

    metrics_list: List[ModelMetrics] = []
    for m_id in model_ids:
        pred_arr = np.asarray(preds_by_model[m_id], dtype=float)
        metrics_list.append(
            compute_error_metrics(
                actuals=actual_arr,
                predictions=pred_arr,
                prev_actuals=prev_arr,
                model_id=m_id,
                notes=notes_by_model[m_id],
            )
        )

    # Sort metrics by RMSE ascending (best model first)
    metrics_list.sort(key=lambda m: (m.rmse, m.mae))
    best_model_id = metrics_list[0].model_id

    series: List[BacktestPoint] = []
    for idx, period_label in enumerate(periods):
        series.append(
            BacktestPoint(
                period=period_label,
                actual=round(actuals[idx], 4),
                predictions={m_id: round(preds_by_model[m_id][idx], 4) for m_id in model_ids},
            )
        )

    return WalkForwardSummary(
        validation_method="Strictly chronological expanding-window (walk-forward) 1-step-ahead CV",
        min_train_size=start_idx,
        test_window_size=k,
        best_model_id=best_model_id,
        metrics=metrics_list,
        series=series,
    )
