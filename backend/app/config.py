"""Configuration and indicator catalog for IndoMacro Forecast."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
CACHE_FILE = DATA_DIR / "cache_idn_macro.json"
FALLBACK_CSV = DATA_DIR / "fallback_idn_macro.csv"
TEMPLATE_CSV = DATA_DIR / "sample_bps_bi_template.csv"

WORLD_BANK_COUNTRY = "IDN"
WORLD_BANK_START_YEAR = 1990
WORLD_BANK_API_BASE = "https://api.worldbank.org/v2"


@dataclass(frozen=True)
class IndicatorSpec:
    key: str
    wb_code: str
    name: str
    short_name: str
    unit: str
    category: str
    description: str
    decimals: int = 2
    higher_is_better: bool = True


CORE_INDICATORS: List[IndicatorSpec] = [
    IndicatorSpec(
        key="gdp_growth",
        wb_code="NY.GDP.MKTP.KD.ZG",
        name="GDP Growth (Annual %)",
        short_name="GDP Growth",
        unit="%",
        category="Output & Growth",
        description="Annual percentage growth rate of real GDP at constant local currency prices.",
        decimals=2,
        higher_is_better=True,
    ),
    IndicatorSpec(
        key="gdp_per_capita",
        wb_code="NY.GDP.PCAP.CD",
        name="GDP per Capita (Current USD)",
        short_name="GDP / Capita",
        unit="USD",
        category="Output & Growth",
        description="Gross domestic product divided by midyear population in current U.S. dollars.",
        decimals=0,
        higher_is_better=True,
    ),
    IndicatorSpec(
        key="inflation_cpi",
        wb_code="FP.CPI.TOTL.ZG",
        name="Inflation, Consumer Prices (Annual %)",
        short_name="Inflation (CPI)",
        unit="%",
        category="Prices & Monetary",
        description="Annual percentage change in the consumer price index (IHK / CPI).",
        decimals=2,
        higher_is_better=False,
    ),
    IndicatorSpec(
        key="exchange_rate",
        wb_code="PA.NUS.FCRF",
        name="Official Exchange Rate (IDR per USD)",
        short_name="USD/IDR Rate",
        unit="IDR/USD",
        category="Prices & Monetary",
        description="Annual period-average official exchange rate in Indonesian Rupiah per U.S. dollar.",
        decimals=0,
        higher_is_better=False,
    ),
    IndicatorSpec(
        key="unemployment_rate",
        wb_code="SL.UEM.TOTL.ZS",
        name="Unemployment Rate (% of Labor Force)",
        short_name="Unemployment",
        unit="%",
        category="Labor Market",
        description="Share of the total labor force without work but available for and seeking employment (ILO modeled).",
        decimals=2,
        higher_is_better=False,
    ),
    IndicatorSpec(
        key="exports_pct_gdp",
        wb_code="NE.EXP.GNFS.ZS",
        name="Exports of Goods & Services (% of GDP)",
        short_name="Exports (% GDP)",
        unit="% of GDP",
        category="External Sector",
        description="Value of all goods and other market services provided to the rest of the world as a share of GDP.",
        decimals=2,
        higher_is_better=True,
    ),
    IndicatorSpec(
        key="imports_pct_gdp",
        wb_code="NE.IMP.GNFS.ZS",
        name="Imports of Goods & Services (% of GDP)",
        short_name="Imports (% GDP)",
        unit="% of GDP",
        category="External Sector",
        description="Value of all goods and other market services received from the rest of the world as a share of GDP.",
        decimals=2,
        higher_is_better=False,
    ),
    IndicatorSpec(
        key="fdi_net_inflows",
        wb_code="BX.KLT.DINV.WD.GD.ZS",
        name="Foreign Direct Investment, Net Inflows (% of GDP)",
        short_name="FDI Inflows",
        unit="% of GDP",
        category="External Sector",
        description="Net inflows of investment to acquire a lasting management interest in Indonesian enterprises.",
        decimals=2,
        higher_is_better=True,
    ),
]

INDICATOR_BY_KEY: Dict[str, IndicatorSpec] = {spec.key: spec for spec in CORE_INDICATORS}
INDICATOR_BY_WB_CODE: Dict[str, IndicatorSpec] = {spec.wb_code: spec for spec in CORE_INDICATORS}
