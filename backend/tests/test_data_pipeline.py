"""Unit tests for Phase 1: World Bank ingestion, cleaning, imputation, fallback, and CSV upload validation."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from app.config import CORE_INDICATORS, FALLBACK_CSV, TEMPLATE_CSV
from app.data.fetcher import load_fallback_csv, refresh_default_dataset
from app.data.processor import (
    build_indicator_metadata,
    clean_macro_dataframe,
    generate_future_periods,
    normalize_period_label,
    parse_uploaded_csv,
)
from app.data.store import DatasetStore


def test_normalize_period_labels():
    assert normalize_period_label("2024") == ("2024", "annual", 202400)
    assert normalize_period_label("2024-Q3") == ("2024-Q3", "quarterly", 202403)
    assert normalize_period_label("2024q1") == ("2024-Q1", "quarterly", 202401)
    assert normalize_period_label("2024-07") == ("2024-07", "monthly", 202407)
    assert normalize_period_label("2024-07-15") == ("2024-07", "monthly", 202407)
    with pytest.raises(ValueError):
        normalize_period_label("not-a-period")


def test_generate_future_periods():
    assert generate_future_periods("2024", "annual", 3) == ["2025", "2026", "2027"]
    assert generate_future_periods("2024-Q3", "quarterly", 3) == ["2024-Q4", "2025-Q1", "2025-Q2"]
    assert generate_future_periods("2024-11", "monthly", 3) == ["2024-12", "2025-01", "2025-02"]


def test_clean_macro_dataframe_imputation_and_sorting():
    raw = pd.DataFrame(
        {
            "period": ["2012", "2010", "2011", "2013", "2014", "2015", "2016", "2017", "2018", "2019"],
            "gdp_growth": [6.0, None, 6.2, None, 5.0, 4.9, 5.0, 5.1, 5.2, None],
            "inflation_cpi": [4.3, 5.1, 5.4, 6.4, 6.4, 6.4, 3.5, 3.8, 3.2, 3.0],
        }
    )
    cleaned, freq, log = clean_macro_dataframe(raw, period_col="period")
    assert freq == "annual"
    assert cleaned["period"].tolist() == [str(y) for y in range(2010, 2020)]
    assert not cleaned.isna().any().any()
    methods = {rec.period: rec.method for rec in log}
    assert "backward_fill" in methods["2010"]
    assert "linear_interpolation" in methods["2013"]
    assert "forward_fill" in methods["2019"]
    # 2013 should be midpoint between 2012 (6.0) and 2014 (5.0)
    val_2013 = float(cleaned.loc[cleaned["period"] == "2013", "gdp_growth"].iloc[0])
    assert abs(val_2013 - 5.5) < 1e-6


def test_fallback_csv_integrity():
    assert FALLBACK_CSV.exists(), "Bundled fallback_idn_macro.csv must exist"
    df, freq, log, source, ts = load_fallback_csv(FALLBACK_CSV)
    assert freq == "annual"
    assert len(df) >= 30
    assert df["period"].is_monotonic_increasing
    assert not df.isna().any().any()
    for spec in CORE_INDICATORS:
        assert spec.key in df.columns, f"Missing indicator {spec.key} in fallback snapshot"
    metas = build_indicator_metadata(df, freq)
    assert len(metas) == len(CORE_INDICATORS)


def test_offline_fallback_behavior(tmp_path: Path):
    cache_file = tmp_path / "cache.json"
    with patch("app.data.fetcher.fetch_all_world_bank_indicators", side_effect=RuntimeError("Offline")):
        df, freq, log, source, ts, used_live = refresh_default_dataset(
            cache_path=cache_file,
            fallback_path=FALLBACK_CSV,
        )
    assert used_live is False
    assert "Fallback" in source
    assert cache_file.exists()
    assert len(df) >= 30


def test_custom_csv_upload_validation_and_rejection(tmp_path: Path):
    # Valid quarterly template
    template_bytes = TEMPLATE_CSV.read_bytes()
    df, freq, log, warnings = parse_uploaded_csv(template_bytes, "bps_bi.csv")
    assert freq == "quarterly"
    assert len(df) >= 30
    assert "bi_rate" in df.columns

    # Store registration
    store = DatasetStore(
        cache_path=tmp_path / "cache.json",
        fallback_path=FALLBACK_CSV,
        uploads_dir=tmp_path / "uploads",
    )
    ds, _ = store.register_upload(template_bytes, "bps_bi.csv", "BPS Quarterly Test")
    assert ds.is_custom is True
    assert ds.frequency == "quarterly"
    assert store.get(ds.dataset_id).summary.row_count == len(df)

    # Reject missing period column
    with pytest.raises(ValueError, match="time column"):
        parse_uploaded_csv(b"foo,bar\n1,2\n3,4\n", "bad.csv")

    # Reject mixed frequencies
    mixed_csv = b"period,gdp_growth\n2020,5.0\n2021-Q1,4.8\n2021-Q2,5.1\n"
    with pytest.raises(ValueError, match="Mixed temporal frequencies"):
        parse_uploaded_csv(mixed_csv, "mixed.csv")

    # Reject too few rows
    short_csv = b"period,gdp_growth\n2020,5.0\n2021,3.7\n2022,5.3\n"
    with pytest.raises(ValueError, match="at least 8"):
        parse_uploaded_csv(short_csv, "short.csv")


def test_live_fx_fallback_chain(tmp_path: Path):
    from app.data.fx_live import clear_fx_memory_cache, get_live_usd_idr

    cache_file = tmp_path / "cache_fx_spot.json"
    clear_fx_memory_cache()

    # 1. Primary fails -> secondary open.er-api succeeds
    with (
        patch("app.data.fx_live._fetch_frankfurter_ytd", side_effect=RuntimeError("down")),
        patch(
            "app.data.fx_live._fetch_open_er_api",
            return_value={
                "spot_rate": 18470.5,
                "as_of_date": "2026-12-30",
                "ytd_year": 2026,
                "ytd_average": None,
                "ytd_observations": 0,
                "change_30d_pct": None,
                "source": "ExchangeRate-API (Open Access Spot)",
                "is_cached_fallback": False,
                "recent_history": [],
            },
        ),
    ):
        resp = get_live_usd_idr(
            wb_latest_period="2025",
            wb_latest_rate=16477.87,
            force_refresh=True,
            cache_path=cache_file,
        )
    assert resp.spot_rate == 18470.5
    assert resp.spread_vs_wb_idr == pytest.approx(1992.63, abs=0.05)
    assert cache_file.exists()

    # 2. Both APIs offline -> disk cache fallback succeeds
    clear_fx_memory_cache()
    with (
        patch("app.data.fx_live._fetch_frankfurter_ytd", side_effect=RuntimeError("offline")),
        patch("app.data.fx_live._fetch_open_er_api", side_effect=RuntimeError("offline")),
    ):
        cached = get_live_usd_idr(
            wb_latest_period="2025",
            wb_latest_rate=16477.87,
            force_refresh=True,
            cache_path=cache_file,
        )
    assert cached.is_cached_fallback is True
    assert cached.spot_rate == 18470.5
    clear_fx_memory_cache()
