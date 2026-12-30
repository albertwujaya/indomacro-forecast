"""Unit tests for Phase 2: forecasting models, prediction intervals, anti-leakage CV, and VAR simulator."""

from __future__ import annotations

import numpy as np
import pytest

from app.config import FALLBACK_CSV
from app.data.fetcher import load_fallback_csv
from app.forecasting.backtest import run_walk_forward_backtest
from app.forecasting.models import run_model_forecast
from app.forecasting.simulator import SCENARIO_PRESETS, run_macro_simulation
from app.schemas import SimulationRequest


@pytest.fixture(scope="module")
def idn_df():
    df, freq, _, _, _ = load_fallback_csv(FALLBACK_CSV)
    return df, freq


@pytest.mark.parametrize("model_id", ["sarimax", "ets", "ml_lag"])
@pytest.mark.parametrize("indicator", ["gdp_growth", "gdp_per_capita", "inflation_cpi", "exchange_rate"])
def test_models_produce_finite_ordered_intervals(idn_df, model_id, indicator):
    df, freq = idn_df
    res = run_model_forecast(df, target_col=indicator, model_id=model_id, horizon=5, frequency=freq)
    assert len(res.point) == 5
    assert np.all(np.isfinite(res.point))
    assert np.all(np.isfinite(res.lower_80))
    assert np.all(np.isfinite(res.upper_80))
    assert np.all(np.isfinite(res.lower_95))
    assert np.all(np.isfinite(res.upper_95))
    # Strict nested confidence intervals
    assert np.all(res.lower_95 <= res.lower_80 + 1e-9)
    assert np.all(res.lower_80 <= res.point + 1e-9)
    assert np.all(res.point <= res.upper_80 + 1e-9)
    assert np.all(res.upper_80 <= res.upper_95 + 1e-9)


def test_walk_forward_has_zero_future_data_leakage(idn_df):
    """
    Anti-leakage test: corrupt the final 3 rows of the dataset with extreme values.
    Walk-forward predictions for all origins BEFORE the corrupted rows must be identical.
    """
    df, freq = idn_df
    corrupted = df.copy()
    corrupt_start = len(df) - 3
    for col in corrupted.columns:
        if col != "period":
            corrupted.loc[corrupt_start:, col] = 99999.0

    bt_clean = run_walk_forward_backtest(df, target_col="gdp_growth", frequency=freq, test_size=6)
    bt_corrupt = run_walk_forward_backtest(corrupted, target_col="gdp_growth", frequency=freq, test_size=6)

    # First 3 points of the 6-step test window occur strictly before corrupt_start
    for idx in range(3):
        clean_pt = bt_clean.series[idx]
        corrupt_pt = bt_corrupt.series[idx]
        assert clean_pt.period == corrupt_pt.period
        for m_id in ("sarimax", "ets", "ml_lag"):
            assert clean_pt.predictions[m_id] == pytest.approx(
                corrupt_pt.predictions[m_id], abs=1e-9
            ), f"Data leakage detected in model {m_id} at period {clean_pt.period}!"


def test_walk_forward_metrics_and_best_model(idn_df):
    df, freq = idn_df
    bt = run_walk_forward_backtest(df, target_col="gdp_growth", frequency=freq)
    assert bt.test_window_size >= 6
    assert len(bt.metrics) == 3
    assert bt.best_model_id == bt.metrics[0].model_id
    for m in bt.metrics:
        assert m.mae >= 0
        assert m.rmse >= m.mae - 1e-6
        assert m.test_points == bt.test_window_size


def test_simulator_baseline_identity_and_directional_economics(idn_df):
    df, freq = idn_df

    # Zero shock => simulated equals baseline identically
    base_req = SimulationRequest(horizon=5, **SCENARIO_PRESETS["baseline"])
    base_resp = run_macro_simulation(df, base_req, frequency=freq)
    for ind in base_resp.results:
        assert abs(ind.avg_delta) < 1e-9
        assert abs(ind.terminal_delta) < 1e-9

    # Rupiah stress => higher USD/IDR and higher inflation than baseline
    stress_req = SimulationRequest(horizon=5, preset="rupiah_stress", **SCENARIO_PRESETS["rupiah_stress"])
    stress_resp = run_macro_simulation(df, stress_req, frequency=freq)
    stress_by_key = {r.indicator_key: r for r in stress_resp.results}
    assert stress_by_key["exchange_rate"].terminal_delta > 500
    assert stress_by_key["inflation_cpi"].avg_delta > 0.2

    # Commodity boom => higher GDP growth than baseline
    boom_req = SimulationRequest(horizon=5, preset="commodity_boom", **SCENARIO_PRESETS["commodity_boom"])
    boom_resp = run_macro_simulation(df, boom_req, frequency=freq)
    boom_by_key = {r.indicator_key: r for r in boom_resp.results}
    assert boom_by_key["gdp_growth"].avg_delta > 0.1
