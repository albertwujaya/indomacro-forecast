"""Multivariate VAR macroeconomic scenario simulator ("What-If Lab").

Estimates a stabilized Vector Autoregression (VAR) directly on Indonesian historical
macroeconomic series so exogenous shocks to USD/IDR exchange rate, inflation,
exports (% of GDP), and FDI net inflows propagate dynamically through GDP growth,
inflation, and external balances over 1-5 periods.
"""

from __future__ import annotations

import warnings
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from statsmodels.tsa.api import VAR

from app.config import INDICATOR_BY_KEY
from app.data.processor import Frequency, generate_future_periods
from app.schemas import (
    SimulationIndicatorResult,
    SimulationRequest,
    SimulationResponse,
    SimulationTrajectoryPoint,
)

warnings.filterwarnings("ignore")

SCENARIO_PRESETS: Dict[str, Dict[str, float]] = {
    "baseline": {
        "exchange_rate_shock_pct": 0.0,
        "inflation_shock_pp": 0.0,
        "export_shock_pp": 0.0,
        "fdi_shock_pp": 0.0,
    },
    "global_slowdown": {
        "exchange_rate_shock_pct": 8.0,
        "inflation_shock_pp": -0.4,
        "export_shock_pp": -3.5,
        "fdi_shock_pp": -0.8,
    },
    "commodity_boom": {
        "exchange_rate_shock_pct": -6.0,
        "inflation_shock_pp": 0.8,
        "export_shock_pp": 4.0,
        "fdi_shock_pp": 1.0,
    },
    "rupiah_stress": {
        "exchange_rate_shock_pct": 18.0,
        "inflation_shock_pp": 2.2,
        "export_shock_pp": -1.0,
        "fdi_shock_pp": -0.6,
    },
}

VAR_CORE_COLS = [
    "gdp_growth",
    "inflation_cpi",
    "exchange_rate",
    "exports_pct_gdp",
    "fdi_net_inflows",
    "unemployment_rate",
]

Z_80 = 1.28155


def _stabilize_var_matrix(A: np.ndarray, max_eig: float = 0.88) -> np.ndarray:
    """Ensure the estimated VAR(1) transition matrix has spectral radius <= max_eig."""
    eigvals = np.linalg.eigvals(A)
    rho = float(np.max(np.abs(eigvals)))
    if rho > max_eig and rho > 0:
        return A * (max_eig / rho)
    return A


def _prepare_var_system(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str], Optional[float]]:
    """
    Build stationary / well-scaled endogenous panel for VAR estimation.
    Converts `exchange_rate` level into percentage change (`fx_pct_change`) so shocks
    in % IDR depreciation map directly to the VAR state vector, then reconstructs IDR levels.
    """
    available = [c for c in VAR_CORE_COLS if c in df.columns]
    if len(available) < 2:
        # Custom dataset fallback: pick up to 5 numeric columns
        available = [c for c in df.columns if c != "period"][:5]

    work = df[["period"] + available].copy()
    last_fx_level: Optional[float] = None

    if "exchange_rate" in work.columns:
        fx = work["exchange_rate"].astype(float)
        last_fx_level = float(fx.iloc[-1])
        work["exchange_rate"] = fx.pct_change() * 100.0
        work = work.iloc[1:].reset_index(drop=True)

    # Trim extreme 1998 Asian Financial Crisis regime outlier (e.g. >3.5 MAD) via winsorization
    # solely for VAR covariance/coefficient stability while preserving post-2000 macroeconomic structure
    state_df = work[available].astype(float).copy()
    if len(state_df) >= 20:
        for col in available:
            med = float(state_df[col].median())
            mad = float(np.median(np.abs(state_df[col] - med))) or float(state_df[col].std()) or 1.0
            bound = 4.0 * 1.4826 * mad
            state_df[col] = state_df[col].clip(med - bound, med + bound)

    return state_df, available, last_fx_level


def _fit_stabilized_var1(state_df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    """
    Fit VAR(1) on Indonesian macro state variables using statsmodels VAR (with ridge
    shrinkage fallback if ill-conditioned), returning (intercept c, matrix A, residual std).
    """
    Y = state_df.to_numpy(dtype=float)
    n_obs, k = Y.shape

    try:
        var_model = VAR(state_df)
        res = var_model.fit(maxlags=1)
        A = np.asarray(res.coefs[0], dtype=float)
        c = np.asarray(res.intercept, dtype=float)
        resid = np.asarray(res.resid, dtype=float)
        model_label = f"VAR(1) Structural Macro System ({k} endogenous Indonesian indicators)"
    except Exception:
        # Regularized VAR(1) via Ridge OLS: Y_t = c + Y_{t-1} A^T + e_t
        X = np.hstack([np.ones((n_obs - 1, 1)), Y[:-1]])
        target = Y[1:]
        reg = np.eye(k + 1) * 1.0
        reg[0, 0] = 0.0
        beta = np.linalg.solve(X.T @ X + reg, X.T @ target)
        c = beta[0]
        A = beta[1:].T
        resid = target - X @ beta
        model_label = f"Regularized VAR(1) Macro System ({k} indicators)"

    A_stable = _stabilize_var_matrix(A, max_eig=0.86)
    # Re-anchor intercept so steady-state mean equals recent structural mean (last 10 periods)
    recent_mean = np.mean(Y[-min(10, n_obs) :], axis=0)
    c_anchored = (np.eye(k) - A_stable) @ recent_mean

    resid_std = np.std(resid, axis=0)
    resid_std = np.where(resid_std < 1e-6, 0.25, resid_std)

    return c_anchored, A_stable, resid_std, model_label


def _build_narrative(
    applied_shocks: Dict[str, float],
    results: List[SimulationIndicatorResult],
    horizon: int,
) -> str:
    if all(abs(v) < 1e-9 for v in applied_shocks.values()):
        return (
            f"Baseline projection over the next {horizon} period(s) with no exogenous macro shocks applied. "
            "Adjust sliders or select a macro preset to compare policy and external risk trajectories."
        )

    parts: List[str] = []
    if abs(applied_shocks["exchange_rate_shock_pct"]) > 0:
        direction = "depreciation" if applied_shocks["exchange_rate_shock_pct"] > 0 else "appreciation"
        parts.append(f"a {abs(applied_shocks['exchange_rate_shock_pct']):.1f}% Rupiah {direction}")
    if abs(applied_shocks["inflation_shock_pp"]) > 0:
        parts.append(f"a {applied_shocks['inflation_shock_pp']:+.1f} pp CPI inflation shock")
    if abs(applied_shocks["export_shock_pp"]) > 0:
        parts.append(f"a {applied_shocks['export_shock_pp']:+.1f} pp exports-to-GDP shock")
    if abs(applied_shocks["fdi_shock_pp"]) > 0:
        parts.append(f"a {applied_shocks['fdi_shock_pp']:+.1f} pp FDI inflow shock")

    shock_text = ", ".join(parts)
    by_key = {r.indicator_key: r for r in results}
    impacts: List[str] = []
    if "gdp_growth" in by_key:
        impacts.append(f"GDP growth shifts by {by_key['gdp_growth'].avg_delta:+.2f} pp/period on average")
    if "inflation_cpi" in by_key:
        impacts.append(f"CPI inflation shifts by {by_key['inflation_cpi'].avg_delta:+.2f} pp/period")
    if "exchange_rate" in by_key:
        impacts.append(f"USD/IDR shifts by {by_key['exchange_rate'].terminal_delta:+,.0f} IDR by the final horizon")

    impact_text = "; ".join(impacts) if impacts else "macro trajectories adjust dynamically via VAR transmission"
    return f"Under {shock_text}, the estimated Indonesian VAR(1) system projects that {impact_text}."


def run_macro_simulation(
    df: pd.DataFrame,
    request: SimulationRequest,
    frequency: Frequency = "annual",
) -> SimulationResponse:
    """Run baseline vs. shocked multivariate VAR simulation."""
    shocks = {
        "exchange_rate_shock_pct": float(request.exchange_rate_shock_pct),
        "inflation_shock_pp": float(request.inflation_shock_pp),
        "export_shock_pp": float(request.export_shock_pp),
        "fdi_shock_pp": float(request.fdi_shock_pp),
    }

    state_df, cols, last_fx_level = _prepare_var_system(df)
    c_vec, A_mat, resid_std, model_label = _fit_stabilized_var1(state_df)
    col_idx = {col: idx for idx, col in enumerate(cols)}
    k = len(cols)
    h = request.horizon

    y_last = state_df.iloc[-1].to_numpy(dtype=float)

    # Structural shock vector injected into horizon step 1 (with realistic persistence decay in step 2)
    shock_vec = np.zeros(k, dtype=float)
    if "exchange_rate" in col_idx:
        shock_vec[col_idx["exchange_rate"]] = shocks["exchange_rate_shock_pct"]
    if "inflation_cpi" in col_idx:
        shock_vec[col_idx["inflation_cpi"]] = shocks["inflation_shock_pp"]
    if "exports_pct_gdp" in col_idx:
        shock_vec[col_idx["exports_pct_gdp"]] = shocks["export_shock_pp"]
    if "fdi_net_inflows" in col_idx:
        shock_vec[col_idx["fdi_net_inflows"]] = shocks["fdi_shock_pp"]

    # Contemporaneous macro transmission estimated from historical residual correlation (Cholesky-ordered)
    # Order: external (exports, fdi, exchange_rate) -> prices (inflation_cpi) -> real activity (gdp_growth, unemployment)
    # Compute historical residual covariance for immediate within-period cross-channel pass-through
    Y_arr = state_df.to_numpy(dtype=float)
    resids = Y_arr[1:] - (c_vec + Y_arr[:-1] @ A_mat.T)
    cov = np.cov(resids.T) if len(resids) > k + 2 else np.diag(resid_std**2)
    if cov.ndim == 0:
        cov = np.array([[float(cov)]])

    # Build bounded contemporaneous response matrix B from historical regression slopes (capped to prevent spurious noise)
    B_contemp = np.zeros((k, k), dtype=float)
    for target_name in ("gdp_growth", "inflation_cpi", "unemployment_rate"):
        if target_name not in col_idx:
            continue
        ti = col_idx[target_name]
        for driver_name in ("exchange_rate", "inflation_cpi", "exports_pct_gdp", "fdi_net_inflows"):
            if driver_name not in col_idx or driver_name == target_name:
                continue
            di = col_idx[driver_name]
            var_d = float(cov[di, di])
            if var_d <= 1e-8:
                continue
            raw_beta = float(cov[ti, di] / var_d)
            # Apply conservative economic-theory bounds alongside empirical slope
            if target_name == "gdp_growth" and driver_name == "exchange_rate":
                beta = float(np.clip(raw_beta, -0.10, -0.02))
            elif target_name == "gdp_growth" and driver_name == "inflation_cpi":
                beta = float(np.clip(raw_beta, -0.35, -0.08))
            elif target_name == "gdp_growth" and driver_name == "exports_pct_gdp":
                beta = float(np.clip(raw_beta, 0.12, 0.45))
            elif target_name == "gdp_growth" and driver_name == "fdi_net_inflows":
                beta = float(np.clip(raw_beta, 0.20, 0.70))
            elif target_name == "inflation_cpi" and driver_name == "exchange_rate":
                beta = float(np.clip(raw_beta, 0.08, 0.28))
            elif target_name == "inflation_cpi" and driver_name == "exports_pct_gdp":
                beta = float(np.clip(raw_beta, 0.0, 0.20))
            elif target_name == "unemployment_rate" and driver_name == "exports_pct_gdp":
                beta = float(np.clip(raw_beta, -0.15, -0.02))
            else:
                beta = float(np.clip(raw_beta, -0.25, 0.25))
            B_contemp[ti, di] = beta

    # Roll forward Baseline and Simulated trajectories
    base_states = np.zeros((h, k), dtype=float)
    sim_states = np.zeros((h, k), dtype=float)

    curr_base = y_last.copy()
    curr_sim = y_last.copy()
    shock_decay = [1.0, 0.35, 0.12, 0.04, 0.0]

    for step in range(h):
        next_base = c_vec + A_mat @ curr_base
        decay = shock_decay[step] if step < len(shock_decay) else 0.0
        step_shock = shock_vec * decay
        contemp_spillover = B_contemp @ step_shock
        next_sim = c_vec + A_mat @ curr_sim + step_shock + contemp_spillover

        base_states[step] = next_base
        sim_states[step] = next_sim
        curr_base = next_base
        curr_sim = next_sim

    # Historical tail (last 5 periods) for visual continuity + h forecast periods
    hist_tail = min(5, len(df))
    hist_periods = df["period"].iloc[-hist_tail:].astype(str).tolist()
    future_periods = generate_future_periods(str(df["period"].iloc[-1]), frequency, h)

    # Choose priority output indicators for the What-If Lab charts
    output_cols = [c for c in ["gdp_growth", "inflation_cpi", "exchange_rate", "exports_pct_gdp", "unemployment_rate"] if c in col_idx]
    if not output_cols:
        output_cols = cols[:4]

    results: List[SimulationIndicatorResult] = []
    for col in output_cols:
        idx = col_idx[col]
        spec = INDICATOR_BY_KEY.get(col)
        name = spec.name if spec else col.replace("_", " ").title()
        unit = spec.unit if spec else "%"

        points: List[SimulationTrajectoryPoint] = []
        for i in range(len(df) - hist_tail, len(df)):
            val = round(float(df[col].iloc[i]), 4)
            points.append(
                SimulationTrajectoryPoint(
                    period=str(df["period"].iloc[i]),
                    is_forecast=False,
                    baseline=val,
                    simulated=val,
                    delta=0.0,
                )
            )

        deltas: List[float] = []
        if col == "exchange_rate" and last_fx_level is not None:
            curr_fx_base = last_fx_level
            curr_fx_sim = last_fx_level
            for step in range(h):
                curr_fx_base = curr_fx_base * (1.0 + base_states[step, idx] / 100.0)
                curr_fx_sim = curr_fx_sim * (1.0 + sim_states[step, idx] / 100.0)
                se_pct = resid_std[idx] * np.sqrt(step + 1)
                low80 = max(1000.0, curr_fx_sim * (1.0 - Z_80 * se_pct / 100.0))
                high80 = curr_fx_sim * (1.0 + Z_80 * se_pct / 100.0)
                delta = curr_fx_sim - curr_fx_base
                deltas.append(delta)
                points.append(
                    SimulationTrajectoryPoint(
                        period=future_periods[step],
                        is_forecast=True,
                        baseline=round(float(curr_fx_base), 2),
                        simulated=round(float(curr_fx_sim), 2),
                        delta=round(float(delta), 2),
                        sim_lower_80=round(float(low80), 2),
                        sim_upper_80=round(float(high80), 2),
                    )
                )
        else:
            for step in range(h):
                b_val = float(base_states[step, idx])
                s_val = float(sim_states[step, idx])
                if col == "unemployment_rate":
                    b_val = max(0.5, b_val)
                    s_val = max(0.5, s_val)
                se = float(resid_std[idx] * np.sqrt(step + 1))
                delta = s_val - b_val
                deltas.append(delta)
                points.append(
                    SimulationTrajectoryPoint(
                        period=future_periods[step],
                        is_forecast=True,
                        baseline=round(b_val, 4),
                        simulated=round(s_val, 4),
                        delta=round(delta, 4),
                        sim_lower_80=round(s_val - Z_80 * se, 4),
                        sim_upper_80=round(s_val + Z_80 * se, 4),
                    )
                )

        results.append(
            SimulationIndicatorResult(
                indicator_key=col,
                indicator_name=name,
                unit=unit,
                avg_delta=round(float(np.mean(deltas)), 4),
                terminal_delta=round(float(deltas[-1]), 4),
                series=points,
            )
        )

    narrative = _build_narrative(shocks, results, h)
    return SimulationResponse(
        dataset_id=request.dataset_id,
        horizon=h,
        model_used=model_label,
        preset=request.preset,
        applied_shocks=shocks,
        narrative=narrative,
        results=results,
    )
