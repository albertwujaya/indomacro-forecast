"""Time-series forecasting models with 80% and 95% prediction intervals.

Models implemented:
1. sarimax  - Auto-AIC SARIMAX with optional strictly lagged exogenous macro drivers
              and analytical confidence intervals.
2. ets      - State-space Exponential Smoothing / Holt-Winters (ETS) with AIC selection
              and analytical/simulated prediction intervals.
3. ml_lag   - Regularized Ridge + LightGBM lag-feature recursive forecaster with
              cross-indicator lag features and residual-bootstrap prediction intervals.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.exponential_smoothing.ets import ETSModel
from statsmodels.tsa.statespace.sarimax import SARIMAX

from app.data.processor import Frequency

warnings.filterwarnings("ignore")

MODEL_REGISTRY: Dict[str, str] = {
    "sarimax": "SARIMAX (Auto-AIC)",
    "ets": "Holt-Winters (ETS)",
    "ml_lag": "LightGBM + Ridge Lag ML",
}

Z_80 = 1.28155
Z_95 = 1.95996


@dataclass
class ModelForecastResult:
    model_id: str
    model_name: str
    point: np.ndarray
    lower_80: np.ndarray
    upper_80: np.ndarray
    lower_95: np.ndarray
    upper_95: np.ndarray
    uncertainty_method: str
    notes: str
    exogenous_features: List[str] = field(default_factory=list)


def _seasonal_periods(frequency: Frequency, n_obs: int) -> Optional[int]:
    if frequency == "quarterly" and n_obs >= 20:
        return 4
    if frequency == "monthly" and n_obs >= 36:
        return 12
    return None


def _is_strictly_positive_level(indicator: str, y: np.ndarray) -> bool:
    """Detect positive trending level indicators like GDP per capita or USD/IDR."""
    if np.any(y <= 0):
        return False
    if indicator in {"gdp_per_capita", "exchange_rate"}:
        return True
    return bool(np.nanmin(y) > 50 and (np.nanmax(y) / np.nanmin(y)) > 2.0)


def _select_exogenous_columns(
    train_df: pd.DataFrame,
    target_col: str,
    max_exog: int = 2,
) -> List[str]:
    """Select top correlated lagged cross-indicators strictly using training data."""
    candidate_cols = [c for c in train_df.columns if c not in {"period", target_col}]
    if not candidate_cols or len(train_df) < 12:
        return []

    target_series = train_df[target_col].astype(float)
    scored: List[Tuple[float, str]] = []
    for col in candidate_cols:
        lagged = train_df[col].astype(float).shift(1)
        valid = pd.concat([target_series, lagged], axis=1).dropna()
        if len(valid) < 8 or valid.iloc[:, 1].std() < 1e-9 or valid.iloc[:, 0].std() < 1e-9:
            continue
        corr = abs(float(valid.iloc[:, 0].corr(valid.iloc[:, 1])))
        if np.isfinite(corr) and corr >= 0.2:
            scored.append((corr, col))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [col for _, col in scored[:max_exog]]


def _project_univariate_driver(series: np.ndarray, horizon: int) -> np.ndarray:
    """Fast damped Holt / drift projection for forecasting exogenous drivers without leakage."""
    y = np.asarray(series, dtype=float)
    if len(y) < 6 or np.std(y) < 1e-9:
        return np.full(horizon, float(y[-1]))
    try:
        model = ETSModel(y, error="add", trend="add", damped_trend=True)
        fit = model.fit(disp=False, maxiter=200)
        fc = np.asarray(fit.forecast(horizon), dtype=float)
        if np.all(np.isfinite(fc)):
            return fc
    except Exception:
        pass
    # Fallback: damped drift toward last 5-period mean
    mean_tail = float(np.mean(y[-min(5, len(y)) :]))
    preds = []
    curr = float(y[-1])
    for _ in range(horizon):
        curr = 0.7 * curr + 0.3 * mean_tail
        preds.append(curr)
    return np.asarray(preds, dtype=float)


def _enforce_interval_ordering(
    point: np.ndarray,
    lower_80: np.ndarray,
    upper_80: np.ndarray,
    lower_95: np.ndarray,
    upper_95: np.ndarray,
    non_negative: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    l80 = np.minimum(lower_80, point)
    u80 = np.maximum(upper_80, point)
    l95 = np.minimum(lower_95, l80)
    u95 = np.maximum(upper_95, u80)
    if non_negative:
        point = np.maximum(point, 0.0)
        l80 = np.maximum(l80, 0.0)
        l95 = np.maximum(l95, 0.0)
    return point, l80, u80, l95, u95


def fit_forecast_sarimax(
    train_df: pd.DataFrame,
    target_col: str,
    horizon: int,
    frequency: Frequency = "annual",
    use_exog: bool = True,
    fast_mode: bool = False,
) -> ModelForecastResult:
    """Fit auto-selected SARIMAX with optional lagged exogenous macro drivers."""
    y_raw = train_df[target_col].astype(float).to_numpy()
    use_log = _is_strictly_positive_level(target_col, y_raw)
    y = np.log(y_raw) if use_log else y_raw.copy()

    exog_cols = _select_exogenous_columns(train_df, target_col, max_exog=2) if (use_exog and len(y) >= 18) else []
    exog_train = None
    exog_future = None
    used_exog: List[str] = []

    if exog_cols:
        # Use strictly lag-1 standardized exogenous drivers to prevent contemporaneous leakage
        exog_frame = pd.DataFrame(index=train_df.index)
        means: Dict[str, float] = {}
        stds: Dict[str, float] = {}
        for col in exog_cols:
            s = train_df[col].astype(float)
            shifted = s.shift(1).bfill()
            mu = float(shifted.mean())
            sd = float(shifted.std()) or 1.0
            means[col] = mu
            stds[col] = sd
            exog_frame[col] = (shifted - mu) / sd

        # Build future lagged exog matrix: step 1 uses last observed train value, steps 2..h use projected driver
        future_rows: Dict[str, List[float]] = {}
        for col in exog_cols:
            hist_vals = train_df[col].astype(float).to_numpy()
            if horizon > 1:
                proj = _project_univariate_driver(hist_vals, horizon - 1)
                lagged_future = np.concatenate([[hist_vals[-1]], proj])
            else:
                lagged_future = np.array([hist_vals[-1]])
            future_rows[col] = ((lagged_future - means[col]) / stds[col]).tolist()

        exog_train = exog_frame.to_numpy(dtype=float)
        exog_future = pd.DataFrame(future_rows)[exog_cols].to_numpy(dtype=float)
        used_exog = exog_cols

    s_period = _seasonal_periods(frequency, len(y))
    if fast_mode:
        candidate_orders = [(1, 1, 0), (0, 1, 1)] if use_log else [(1, 0, 0), (1, 1, 0), (0, 1, 1)]
    elif use_log:
        candidate_orders = [(1, 1, 0), (0, 1, 1), (1, 1, 1), (2, 1, 0)]
    else:
        candidate_orders = [(1, 0, 0), (1, 0, 1), (2, 0, 0), (0, 1, 1), (1, 1, 0), (1, 1, 1)]

    seasonal_orders = [(0, 0, 0, 0)]
    if not fast_mode and s_period == 4 and len(y) >= 24:
        seasonal_orders.append((1, 0, 0, 4))

    best_fit = None
    best_aic = np.inf
    best_desc = "ARIMA(1,1,0)"
    best_with_exog = False

    # Try with exogenous first if available, and also univariate, picking lowest AIC
    exog_variants = [(exog_train, exog_future, used_exog)] if exog_train is not None else []
    exog_variants.append((None, None, []))

    for ex_tr, ex_fu, ex_names in exog_variants:
        for order in candidate_orders:
            for s_order in seasonal_orders:
                try:
                    model = SARIMAX(
                        y,
                        exog=ex_tr,
                        order=order,
                        seasonal_order=s_order,
                        trend="c" if order[1] == 0 else "n",
                        enforce_stationarity=True,
                        enforce_invertibility=True,
                    )
                    res = model.fit(disp=False, maxiter=150)
                    if not np.isfinite(res.aic):
                        continue
                    fc_check = res.get_forecast(steps=horizon, exog=ex_fu)
                    mean_check = np.asarray(fc_check.predicted_mean, dtype=float)
                    if not np.all(np.isfinite(mean_check)):
                        continue
                    # Guard against absurd blow-ups on short macro series
                    y_span = max(float(np.ptp(y)), 1.0)
                    if np.max(np.abs(mean_check - y[-1])) > 3.5 * y_span:
                        continue
                    if res.aic < best_aic:
                        best_aic = float(res.aic)
                        best_fit = (res, ex_fu, ex_names)
                        s_txt = f"x{s_order}" if s_order[3] > 0 else ""
                        log_txt = " [log]" if use_log else ""
                        ex_txt = f" + exog({','.join(ex_names)})" if ex_names else ""
                        best_desc = f"SARIMAX{order}{s_txt}{log_txt}{ex_txt}"
                        best_with_exog = bool(ex_names)
                except Exception:
                    continue

    if best_fit is not None:
        res, ex_fu, ex_names = best_fit
        fc = res.get_forecast(steps=horizon, exog=ex_fu)
        mean = np.asarray(fc.predicted_mean, dtype=float)
        ci80 = np.asarray(fc.conf_int(alpha=0.20), dtype=float)
        ci95 = np.asarray(fc.conf_int(alpha=0.05), dtype=float)
        l80, u80 = ci80[:, 0], ci80[:, 1]
        l95, u95 = ci95[:, 0], ci95[:, 1]
        if use_log:
            mean = np.exp(mean)
            l80, u80 = np.exp(l80), np.exp(u80)
            l95, u95 = np.exp(l95), np.exp(u95)
        point, l80, u80, l95, u95 = _enforce_interval_ordering(
            mean, l80, u80, l95, u95, non_negative=use_log or target_col == "unemployment_rate"
        )
        return ModelForecastResult(
            model_id="sarimax",
            model_name=MODEL_REGISTRY["sarimax"],
            point=point,
            lower_80=l80,
            upper_80=u80,
            lower_95=l95,
            upper_95=u95,
            uncertainty_method="Analytical Gaussian state-space prediction intervals (80% & 95%)",
            notes=best_desc,
            exogenous_features=ex_names if best_with_exog else [],
        )

    # Robust random-walk fallback if every SARIMAX order fails
    diffs = np.diff(y_raw)
    sigma = float(np.std(diffs)) if len(diffs) > 1 else max(abs(float(y_raw[-1])) * 0.05, 0.5)
    steps = np.arange(1, horizon + 1, dtype=float)
    point = np.full(horizon, float(y_raw[-1]))
    se = sigma * np.sqrt(steps)
    point, l80, u80, l95, u95 = _enforce_interval_ordering(
        point,
        point - Z_80 * se,
        point + Z_80 * se,
        point - Z_95 * se,
        point + Z_95 * se,
        non_negative=use_log,
    )
    return ModelForecastResult(
        model_id="sarimax",
        model_name=MODEL_REGISTRY["sarimax"],
        point=point,
        lower_80=l80,
        upper_80=u80,
        lower_95=l95,
        upper_95=u95,
        uncertainty_method="Random-walk analytical prediction intervals (fallback)",
        notes="ARIMA(0,1,0) fallback",
    )


def fit_forecast_ets(
    train_df: pd.DataFrame,
    target_col: str,
    horizon: int,
    frequency: Frequency = "annual",
) -> ModelForecastResult:
    """Fit state-space Exponential Smoothing / Holt-Winters (ETS) with AIC selection."""
    y_raw = train_df[target_col].astype(float).to_numpy()
    use_log = _is_strictly_positive_level(target_col, y_raw)
    y = np.log(y_raw) if use_log else y_raw.copy()

    s_period = _seasonal_periods(frequency, len(y))
    candidates: List[Tuple[Optional[str], bool, Optional[str], Optional[int]]] = [
        (None, False, None, None),
        ("add", True, None, None),
        ("add", False, None, None),
    ]
    if s_period is not None:
        candidates.append(("add", True, "add", s_period))
        candidates.append((None, False, "add", s_period))

    best_fit = None
    best_aic = np.inf
    best_desc = "ETS(A,Ad,N)"

    for trend, damped, seasonal, sp in candidates:
        try:
            model = ETSModel(
                y,
                error="add",
                trend=trend,
                damped_trend=damped if trend is not None else False,
                seasonal=seasonal,
                seasonal_periods=sp,
            )
            res = model.fit(disp=False, maxiter=250)
            if not np.isfinite(res.aic):
                continue
            pred = res.get_prediction(start=len(y), end=len(y) + horizon - 1)
            mean_check = np.asarray(pred.predicted_mean, dtype=float)
            if not np.all(np.isfinite(mean_check)):
                continue
            if res.aic < best_aic:
                best_aic = float(res.aic)
                best_fit = (res, pred)
                t_code = "Ad" if (trend == "add" and damped) else ("A" if trend == "add" else "N")
                s_code = f"A({sp})" if seasonal else "N"
                log_txt = " [log]" if use_log else ""
                best_desc = f"ETS(A,{t_code},{s_code}){log_txt}"
        except Exception:
            continue

    if best_fit is not None:
        _, pred = best_fit
        mean = np.asarray(pred.predicted_mean, dtype=float)
        ci80 = np.asarray(pred.pred_int(alpha=0.20), dtype=float)
        ci95 = np.asarray(pred.pred_int(alpha=0.05), dtype=float)
        l80, u80 = ci80[:, 0], ci80[:, 1]
        l95, u95 = ci95[:, 0], ci95[:, 1]
        if use_log:
            mean = np.exp(mean)
            l80, u80 = np.exp(l80), np.exp(u80)
            l95, u95 = np.exp(l95), np.exp(u95)
        point, l80, u80, l95, u95 = _enforce_interval_ordering(
            mean, l80, u80, l95, u95, non_negative=use_log or target_col == "unemployment_rate"
        )
        return ModelForecastResult(
            model_id="ets",
            model_name=MODEL_REGISTRY["ets"],
            point=point,
            lower_80=l80,
            upper_80=u80,
            lower_95=l95,
            upper_95=u95,
            uncertainty_method="Analytical state-space ETS prediction intervals (80% & 95%)",
            notes=best_desc,
        )

    # Fallback: Simple exponential smoothing with residual SE
    alpha = 0.4
    level = float(y_raw[0])
    residuals = []
    for val in y_raw[1:]:
        residuals.append(float(val) - level)
        level = alpha * float(val) + (1 - alpha) * level
    sigma = float(np.std(residuals)) if residuals else 1.0
    steps = np.arange(1, horizon + 1, dtype=float)
    point = np.full(horizon, level)
    se = sigma * np.sqrt(1 + (steps - 1) * (alpha**2))
    point, l80, u80, l95, u95 = _enforce_interval_ordering(
        point,
        point - Z_80 * se,
        point + Z_80 * se,
        point - Z_95 * se,
        point + Z_95 * se,
        non_negative=use_log,
    )
    return ModelForecastResult(
        model_id="ets",
        model_name=MODEL_REGISTRY["ets"],
        point=point,
        lower_80=l80,
        upper_80=u80,
        lower_95=l95,
        upper_95=u95,
        uncertainty_method="SES analytical residual intervals (fallback)",
        notes="ETS(A,N,N) fallback",
    )


def _build_ml_feature_row(
    history: List[float],
    exog_values: List[float],
    n_lags: int,
) -> np.ndarray:
    """Build strictly causal lag + rolling + momentum + cross-indicator features."""
    feats: List[float] = []
    for lag in range(1, n_lags + 1):
        feats.append(history[-lag])
    window = history[-min(3, len(history)) :]
    feats.append(float(np.mean(window)))
    feats.append(float(np.std(window)) if len(window) > 1 else 0.0)
    feats.append(history[-1] - history[-2] if len(history) >= 2 else 0.0)
    feats.extend(exog_values)
    return np.asarray(feats, dtype=float)


def fit_forecast_ml_lag(
    train_df: pd.DataFrame,
    target_col: str,
    horizon: int,
    frequency: Frequency = "annual",
    n_bootstrap: int = 250,
) -> ModelForecastResult:
    """
    Regularized Ridge + LightGBM lag-feature recursive multi-step forecaster.

    - Strictly causal lag features (y_{t-1..t-3}, 3-period rolling mean/std, momentum)
      plus lagged top correlated macro indicators.
    - Predicts target change (delta = y_t - y_{t-1}) for trending positive series (like
      GDP per capita & USD/IDR) or level for stationary rates.
    - Uncertainty bands computed via recursive residual bootstrap (250 trajectories).
    """
    y_raw = train_df[target_col].astype(float).to_numpy()
    use_diff = _is_strictly_positive_level(target_col, y_raw)
    work_series = np.log(y_raw) if use_diff else y_raw.copy()

    n_lags = 3 if len(work_series) >= 12 else 2
    exog_cols = _select_exogenous_columns(train_df, target_col, max_exog=2)

    # Pre-extract exogenous arrays strictly from train_df
    exog_arrays: Dict[str, np.ndarray] = {}
    for col in exog_cols:
        arr = train_df[col].astype(float).to_numpy()
        exog_arrays[col] = np.log(arr) if _is_strictly_positive_level(col, arr) else arr

    # Build supervised training matrix strictly from past observations
    X_rows: List[np.ndarray] = []
    y_targets: List[float] = []
    for t in range(n_lags, len(work_series)):
        hist = work_series[:t].tolist()
        ex_vals = [float(exog_arrays[c][t - 1]) for c in exog_cols]
        X_rows.append(_build_ml_feature_row(hist, ex_vals, n_lags))
        if use_diff:
            y_targets.append(float(work_series[t] - work_series[t - 1]))
        else:
            y_targets.append(float(work_series[t]))

    X_train = np.vstack(X_rows)
    y_train = np.asarray(y_targets, dtype=float)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_train)

    ridge = Ridge(alpha=3.0)
    ridge.fit(X_scaled, y_train)
    ridge_insample = ridge.predict(X_scaled)

    use_lgbm = len(y_train) >= 16
    lgbm: Optional[LGBMRegressor] = None
    if use_lgbm:
        lgbm = LGBMRegressor(
            n_estimators=45,
            learning_rate=0.06,
            max_depth=2,
            num_leaves=4,
            min_child_samples=max(3, len(y_train) // 6),
            subsample=0.85,
            colsample_bytree=0.85,
            reg_alpha=0.5,
            reg_lambda=2.0,
            random_state=42,
            verbose=-1,
        )
        lgbm.fit(X_train, y_train)
        lgbm_insample = lgbm.predict(X_train)
        insample_pred = 0.55 * ridge_insample + 0.45 * lgbm_insample
        model_note = f"55% Ridge + 45% LightGBM ({n_lags} lags + rolling + {len(exog_cols)} macro drivers)"
    else:
        insample_pred = ridge_insample
        model_note = f"Regularized Ridge ({n_lags} lags + rolling + {len(exog_cols)} macro drivers)"

    residuals = y_train - insample_pred
    # Adjust residual scale for small-sample degrees of freedom so bootstrap isn't under-dispersed
    dof_scale = np.sqrt(len(y_train) / max(len(y_train) - min(X_train.shape[1], len(y_train) - 2), 2))
    residuals = (residuals - np.mean(residuals)) * min(dof_scale, 1.5)
    # Trim extreme single-year crisis residuals (e.g., 1998 AFC) at 95th percentile for realistic bands
    if len(residuals) >= 12:
        cap = float(np.percentile(np.abs(residuals), 92))
        residuals = np.clip(residuals, -cap, cap)

    # Project exogenous features forward using training data ONLY
    future_exog_matrix: List[List[float]] = []
    projected_exogs: Dict[str, np.ndarray] = {}
    for col in exog_cols:
        arr = exog_arrays[col]
        if horizon > 1:
            proj = _project_univariate_driver(arr, horizon - 1)
            projected_exogs[col] = np.concatenate([[arr[-1]], proj])
        else:
            projected_exogs[col] = np.array([arr[-1]])
    for h in range(horizon):
        future_exog_matrix.append([float(projected_exogs[c][h]) for c in exog_cols])

    def _predict_one(feat_row: np.ndarray) -> float:
        x2d = feat_row.reshape(1, -1)
        r_val = float(ridge.predict(scaler.transform(x2d))[0])
        if lgbm is not None:
            l_val = float(lgbm.predict(x2d)[0])
            return 0.55 * r_val + 0.45 * l_val
        return r_val

    # Point forecast via recursive roll-forward
    point_hist = work_series.tolist()
    point_work = np.zeros(horizon, dtype=float)
    for h in range(horizon):
        feat = _build_ml_feature_row(point_hist, future_exog_matrix[h], n_lags)
        pred_val = _predict_one(feat)
        next_val = point_hist[-1] + pred_val if use_diff else pred_val
        point_work[h] = next_val
        point_hist.append(next_val)

    # Residual bootstrap for genuine multi-step uncertainty propagation
    if n_bootstrap <= 0:
        sigma = float(np.std(residuals)) if len(residuals) > 1 else 0.5
        steps = np.arange(1, horizon + 1, dtype=float)
        se = sigma * np.sqrt(steps)
        l80, u80 = point_work - Z_80 * se, point_work + Z_80 * se
        l95, u95 = point_work - Z_95 * se, point_work + Z_95 * se
    else:
        rng = np.random.default_rng(42)
        sim_paths = np.zeros((n_bootstrap, horizon), dtype=float)
        res_pool = residuals if len(residuals) > 0 else np.array([0.0])
        for b in range(n_bootstrap):
            sim_hist = work_series.tolist()
            for h in range(horizon):
                feat = _build_ml_feature_row(sim_hist, future_exog_matrix[h], n_lags)
                pred_val = _predict_one(feat)
                shock = float(rng.choice(res_pool))
                next_val = (sim_hist[-1] + pred_val + shock) if use_diff else (pred_val + shock)
                sim_paths[b, h] = next_val
                sim_hist.append(next_val)

        l80 = np.percentile(sim_paths, 10, axis=0)
        u80 = np.percentile(sim_paths, 90, axis=0)
        l95 = np.percentile(sim_paths, 2.5, axis=0)
        u95 = np.percentile(sim_paths, 97.5, axis=0)

    if use_diff:
        point = np.exp(point_work)
        l80, u80 = np.exp(l80), np.exp(u80)
        l95, u95 = np.exp(l95), np.exp(u95)
    else:
        point = point_work

    point, l80, u80, l95, u95 = _enforce_interval_ordering(
        point, l80, u80, l95, u95, non_negative=use_diff or target_col == "unemployment_rate"
    )
    return ModelForecastResult(
        model_id="ml_lag",
        model_name=MODEL_REGISTRY["ml_lag"],
        point=point,
        lower_80=l80,
        upper_80=u80,
        lower_95=l95,
        upper_95=u95,
        uncertainty_method=f"Recursive residual bootstrap ({n_bootstrap} Monte Carlo trajectories, 80% & 95%)",
        notes=model_note,
        exogenous_features=exog_cols,
    )


def run_model_forecast(
    train_df: pd.DataFrame,
    target_col: str,
    model_id: str,
    horizon: int,
    frequency: Frequency = "annual",
    fast_mode: bool = False,
) -> ModelForecastResult:
    if model_id == "sarimax":
        return fit_forecast_sarimax(
            train_df, target_col, horizon=horizon, frequency=frequency, fast_mode=fast_mode
        )
    if model_id == "ets":
        return fit_forecast_ets(train_df, target_col, horizon=horizon, frequency=frequency)
    if model_id == "ml_lag":
        return fit_forecast_ml_lag(
            train_df,
            target_col,
            horizon=horizon,
            frequency=frequency,
            n_bootstrap=0 if fast_mode else 250,
        )
    raise ValueError(f"Unknown model_id '{model_id}'. Choose from: sarimax, ets, ml_lag, best.")
