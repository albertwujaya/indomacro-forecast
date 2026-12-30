"""Integration tests for FastAPI endpoints and OpenAPI schema."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import TEMPLATE_CSV
from app.main import app


client = TestClient(app)


def test_health_and_openapi():
    with TestClient(app) as c:
        resp = c.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["country"] == "IDN"
        assert len(body["datasets"]) >= 1

        schema_resp = c.get("/openapi.json")
        assert schema_resp.status_code == 200
        paths = schema_resp.json()["paths"]
        for expected in [
            "/api/health",
            "/api/indicators",
            "/api/data",
            "/api/data/refresh",
            "/api/data/upload",
            "/api/overview",
            "/api/forecast",
            "/api/backtest",
            "/api/correlations",
            "/api/simulate",
        ]:
            assert expected in paths


def test_data_overview_forecast_backtest_correlations_and_simulate():
    with TestClient(app) as c:
        ind_resp = c.get("/api/indicators")
        assert ind_resp.status_code == 200
        assert len(ind_resp.json()) == 8

        data_resp = c.get("/api/data")
        assert data_resp.status_code == 200
        assert len(data_resp.json()["records"]) >= 30

        ov_resp = c.get("/api/overview")
        assert ov_resp.status_code == 200
        assert len(ov_resp.json()["kpis"]) == 6

        fc_resp = c.get("/api/forecast?indicator=gdp_growth&horizon=5&model=best")
        assert fc_resp.status_code == 200
        fc_data = fc_resp.json()
        assert fc_data["horizon"] == 5
        assert len(fc_data["metrics"]) == 3
        future_pts = [p for p in fc_data["series"] if p["actual"] is None]
        assert len(future_pts) == 5

        bt_resp = c.get("/api/backtest?indicator=inflation_cpi")
        assert bt_resp.status_code == 200
        assert len(bt_resp.json()["series"]) >= 6

        corr_resp = c.get("/api/correlations")
        assert corr_resp.status_code == 200
        corr_data = corr_resp.json()
        assert len(corr_data["matrix"]) == 8
        assert corr_data["matrix"][0][0] == 1.0

        sim_resp = c.post(
            "/api/simulate",
            json={
                "dataset_id": "default",
                "horizon": 4,
                "preset": "global_slowdown",
                "exchange_rate_shock_pct": 8.0,
                "inflation_shock_pp": -0.4,
                "export_shock_pp": -3.5,
                "fdi_shock_pp": -0.8,
            },
        )
        assert sim_resp.status_code == 200
        sim_data = sim_resp.json()
        assert sim_data["horizon"] == 4
        assert len(sim_data["results"]) >= 3

        fx_resp = c.get("/api/fx/live")
        assert fx_resp.status_code == 200
        fx_data = fx_resp.json()
        assert fx_data["pair"] == "USD/IDR"
        assert fx_data["spot_rate"] > 10000
        assert fx_data["wb_latest_annual_avg"] is not None


def test_csv_template_and_custom_upload_end_to_end(tmp_path, monkeypatch):
    from app.data.store import dataset_store

    monkeypatch.setattr(dataset_store, "_uploads_dir", tmp_path)
    with TestClient(app) as c:
        tpl_resp = c.get("/api/data/template")
        assert tpl_resp.status_code == 200
        assert "gdp_growth" in tpl_resp.text

        # Upload valid quarterly BPS/BI CSV
        raw = TEMPLATE_CSV.read_bytes()
        up_resp = c.post(
            "/api/data/upload",
            files={"file": ("bps_quarterly.csv", raw, "text/csv")},
            data={"name": "BPS Quarterly Upload"},
        )
        assert up_resp.status_code == 200
        ds_id = up_resp.json()["dataset"]["dataset_id"]
        assert up_resp.json()["dataset"]["frequency"] == "quarterly"

        # Forecast immediately on uploaded custom dataset
        fc_resp = c.get(f"/api/forecast?indicator=bi_rate&horizon=4&model=best&dataset_id={ds_id}")
        assert fc_resp.status_code == 200
        assert fc_resp.json()["frequency"] == "quarterly"

        # Reject invalid CSV with 422
        bad_resp = c.post(
            "/api/data/upload",
            files={"file": ("invalid.csv", b"col_a,col_b\n1,2\n3,4\n", "text/csv")},
        )
        assert bad_resp.status_code == 422
        dataset_store._datasets.pop(ds_id, None)
