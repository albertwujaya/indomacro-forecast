# IndoMacro Forecast

**IndoMacro Forecast** is a full-stack macroeconomic analytics, time-series forecasting, walk-forward validation, and multivariate What-If scenario simulation web application focused on **Indonesia (`IDN`)**.

---

## Architecture & Repository Layout

```text
indomacro-forecast/
├── backend/                     # Python 3.11+ / FastAPI / Statsmodels / LightGBM / Scikit-learn
│   ├── app/
│   │   ├── main.py              # FastAPI endpoints, OpenAPI docs, CORS, lifespan
│   │   ├── config.py            # World Bank indicator catalog & paths
│   │   ├── schemas.py           # Pydantic v2 request/response contracts
│   │   ├── data/
│   │   │   ├── fetcher.py       # World Bank Open Data API v2 fetcher + local JSON cache + CSV fallback
│   │   │   ├── processor.py     # Temporal normalization, audited imputation, strict CSV upload validator
│   │   │   └── store.py         # Active dataset registry (default + uploaded custom datasets)
│   │   └── forecasting/
│   │       ├── models.py        # Auto-AIC SARIMAX, state-space Holt-Winters ETS, LightGBM + Ridge lag ML
│   │       ├── backtest.py      # Chronological expanding-window walk-forward CV + MAE/RMSE/MAPE/Dir.Acc
│   │       └── simulator.py     # Stabilized multivariate VAR(1) What-If scenario simulator
│   ├── tests/                   # Pytest unit, anti-leakage, and FastAPI integration tests
│   └── requirements.txt
├── frontend/                    # Vite + React + TypeScript + Tailwind CSS + Recharts + Lucide
│   └── src/
│       ├── api/client.ts        # Typed REST client
│       ├── types/macro.ts       # Shared TypeScript interfaces
│       └── components/          # ExecutiveOverview, ModelDiagnostics, ScenarioSimulator,
│                                # DataExplorer, Header, MethodologyFooter
├── data/
│   ├── fallback_idn_macro.csv   # Bundled real Indonesian historical snapshot (1990–2025)
│   ├── cache_idn_macro.json     # Local World Bank API cache with provenance & imputation audit
│   └── sample_bps_bi_template.csv # Downloadable quarterly BPS / Bank Indonesia upload template
└── README.md
```

---

## Data Sources & Imputation Policy

### Default Live Source — World Bank Open Data API (`IDN`, 1990–latest)
No API key is required. All 8 indicators are fetched concurrently and cached in `data/cache_idn_macro.json` (with automatic fallback to `data/fallback_idn_macro.csv` if offline):

| Key | World Bank Indicator Code | Description |
| :--- | :--- | :--- |
| `gdp_growth` | `NY.GDP.MKTP.KD.ZG` | GDP Growth (Annual %) |
| `gdp_per_capita` | `NY.GDP.PCAP.CD` | GDP per Capita (Current USD) |
| `inflation_cpi` | `FP.CPI.TOTL.ZG` | Inflation, Consumer Prices / CPI (Annual %) |
| `exchange_rate` | `PA.NUS.FCRF` | Official Exchange Rate (IDR per USD) |
| `unemployment_rate` | `SL.UEM.TOTL.ZS` | Unemployment Rate (% of Total Labor Force) |
| `exports_pct_gdp` | `NE.EXP.GNFS.ZS` | Exports of Goods & Services (% of GDP) |
| `imports_pct_gdp` | `NE.IMP.GNFS.ZS` | Imports of Goods & Services (% of GDP) |
| `fdi_net_inflows` | `BX.KLT.DINV.WD.GD.ZS` | Foreign Direct Investment, Net Inflows (% of GDP) |

### Custom BPS / Bank Indonesia CSV Upload
Upload quarterly (`YYYY-Q1`–`YYYY-Q4`), monthly (`YYYY-MM` / `YYYY-MM-DD`), or annual (`YYYY`) CSV files from **BPS (Badan Pusat Statistik)** or **Bank Indonesia** (e.g., BI-Rate, quarterly PDB, monthly IHK) via the **Data & Upload** tab or `POST /api/data/upload`. Download a ready-to-use template at `GET /api/data/template`.

### Transparent Missing-Value Handling
- Interior gaps: **linear temporal interpolation**.
- Leading edge gaps (e.g., ILO unemployment series starting in 1991): **backward fill**.
- Trailing publication lags: **forward fill**.
- Every imputed cell is recorded in the dataset's `imputation_log` and exposed in the UI.

---

## Forecasting & Validation Methodology

1. **Models Compared**:
   - **SARIMAX (Auto-AIC)**: Grid-selected ARIMA/SARIMAX with strictly lagged (`t-1`) correlated macroeconomic drivers and analytical state-space 80% / 95% confidence intervals (log-transformed for strictly positive trending level series like GDP per Capita and USD/IDR).
   - **Holt-Winters (ETS)**: State-space Exponential Smoothing (`ETSModel`) with AIC selection across damped/undamped trend and seasonal components, plus analytical state-space prediction intervals.
   - **LightGBM + Ridge Lag ML**: Regularized 55% Ridge + 45% shallow LightGBM ensemble trained on strictly causal target lags (`y_{t-1..t-3}`), 3-period rolling mean/std, momentum, and lagged cross-indicators, rolled forward recursively with **250-trajectory residual bootstrap** 80% & 95% prediction intervals.
2. **Strict Anti-Leakage Validation**:
   - Chronological expanding-window **walk-forward cross-validation** (never random splits). At every origin `t`, models, scalers, exogenous feature selectors, and exogenous forecasts only see rows `< t`.
   - Reports **MAE**, **RMSE**, **MAPE**, and **Directional Accuracy (%)**, automatically selecting the lowest-RMSE performer in `Auto-Best` mode.
3. **Multivariate What-If Scenario Simulator (`/api/simulate`)**:
   - Fits a stabilized **VAR(1)** structural system on Indonesian historical macro variables (`gdp_growth`, `inflation_cpi`, `exchange_rate` % change, `exports_pct_gdp`, `fdi_net_inflows`, `unemployment_rate`) with empirically calibrated contemporaneous pass-through.
   - Supports presets (**Baseline**, **Global Slowdown**, **Commodity Boom**, **Rupiah Stress**) and real-time custom shocks.

### Does it beat a simple guess?

Average one-year-ahead error (MAE) over the last 8 years of the bundled data, compared with repeating last year's value. Lower is better.

| Indicator | Picked model | Its average error | Repeating last year | Difference |
| :--- | :--- | ---: | ---: | ---: |
| GDP Growth | LightGBM + Ridge Lag ML | 1.24 | 1.88 | -34% |
| GDP / Capita | LightGBM + Ridge Lag ML | 219.65 | 220.90 | -1% |
| Inflation (CPI) | Holt-Winters (ETS) | 1.25 | 0.90 | +39% |
| USD/IDR Rate | LightGBM + Ridge Lag ML | 273.11 | 477.96 | -43% |
| Unemployment | Holt-Winters (ETS) | 0.37 | 0.39 | -5% |
| Exports (% GDP) | SARIMAX (Auto-AIC) | 1.75 | 1.93 | -9% |
| Imports (% GDP) | LightGBM + Ridge Lag ML | 1.38 | 2.11 | -34% |
| FDI Inflows | Holt-Winters (ETS) | 0.15 | 0.22 | -31% |

- The models clearly help for GDP growth, the rupiah, imports and foreign investment. They add little for GDP per capita, unemployment and exports.
- For inflation, repeating last year's value is better than all three models.
- Eight test years is a small sample, and the picked model was chosen on the same eight years, so real errors are likely to be larger.

Reproduce it from `backend/` with `python -m app.forecasting.compare_naive`.

---

## Local Setup & Run Commands

### 1. Backend (FastAPI)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run backend API (http://127.0.0.1:8000 | Swagger Docs: http://127.0.0.1:8000/docs)
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Run Backend Tests (Data Integrity, Leakage Checks & API Integration)
```bash
cd backend
PYTHONPATH=. .venv/bin/pytest -v
```

### 3. Frontend (Vite + React + TypeScript)
```bash
cd frontend
npm install

# Run frontend dev server (http://127.0.0.1:5173, proxies /api -> http://127.0.0.1:8000)
npm run dev
```

### 4. Production Frontend Build
```bash
cd frontend
npm run build
```

---

## Key API Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service status, provenance, active datasets |
| `GET` | `/api/indicators` | Indicator metadata & descriptive stats |
| `GET` | `/api/data` | Cleaned historical table & imputation audit log |
| `POST` | `/api/data/refresh` | Re-fetch live World Bank `IDN` data & refresh cache |
| `POST` | `/api/data/upload` | Validate & activate custom BPS/BI CSV dataset |
| `GET` | `/api/data/template` | Download sample quarterly BPS/BI CSV template |
| `GET` | `/api/overview` | Executive KPI summary across core indicators |
| `GET` | `/api/forecast` | Multi-horizon point forecast + 80% & 95% intervals |
| `GET` | `/api/backtest` | Walk-forward CV actual vs. predicted & accuracy metrics |
| `GET` | `/api/correlations` | Pairwise Pearson correlation matrix |
| `POST` | `/api/simulate` | Multivariate VAR(1) What-If scenario simulation |
| `GET` | `/api/fx/live` | Live Spot USD/IDR & YTD average via Frankfurter (ECB) with ExchangeRate-API & local cache fallback |

---

> **Disclaimer**: All forecasts, prediction intervals, and scenario outputs are statistical projections derived from historical macroeconomic data and do not constitute financial, investment, or policy advice.
