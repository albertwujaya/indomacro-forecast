"""World Bank Open Data API client (IDN) with local caching and CSV fallback."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import pandas as pd

from app.config import (
    CACHE_FILE,
    CORE_INDICATORS,
    DATA_DIR,
    FALLBACK_CSV,
    WORLD_BANK_API_BASE,
    WORLD_BANK_COUNTRY,
    WORLD_BANK_START_YEAR,
)
from app.data.processor import Frequency, clean_macro_dataframe
from app.schemas import ImputationRecord

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fetch_world_bank_indicator(
    wb_code: str,
    country: str = WORLD_BANK_COUNTRY,
    start_year: int = WORLD_BANK_START_YEAR,
    end_year: Optional[int] = None,
    timeout: float = 15.0,
) -> Dict[str, Optional[float]]:
    """Fetch a single indicator time series from the World Bank Open Data v2 API."""
    target_end = end_year or datetime.now(timezone.utc).year
    url = (
        f"{WORLD_BANK_API_BASE}/country/{country}/indicator/{wb_code}"
        f"?format=json&per_page=100&date={start_year}:{target_end}"
    )
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        payload = resp.json()

    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise ValueError(f"Unexpected World Bank payload for indicator {wb_code}")

    values: Dict[str, Optional[float]] = {}
    for entry in payload[1]:
        year_str = str(entry.get("date", "")).strip()
        if not year_str.isdigit():
            continue
        raw_val = entry.get("value")
        values[year_str] = float(raw_val) if raw_val is not None else None
    return values


def fetch_all_world_bank_indicators(timeout: float = 15.0) -> pd.DataFrame:
    """Fetch all 8 core Indonesian macroeconomic indicators concurrently from World Bank Open Data API."""
    series_by_key: Dict[str, Dict[str, Optional[float]]] = {}
    all_years: set[str] = set()

    with ThreadPoolExecutor(max_workers=len(CORE_INDICATORS)) as pool:
        future_map = {
            pool.submit(fetch_world_bank_indicator, spec.wb_code, WORLD_BANK_COUNTRY, WORLD_BANK_START_YEAR, None, timeout): spec
            for spec in CORE_INDICATORS
        }
        for future in as_completed(future_map):
            spec = future_map[future]
            series = future.result()
            series_by_key[spec.key] = series
            all_years.update(series.keys())

    if not all_years:
        raise ValueError("World Bank API returned zero observations for Indonesia (IDN).")

    rows: List[Dict[str, Any]] = []
    for year in sorted(all_years):
        row: Dict[str, Any] = {"period": year}
        for spec in CORE_INDICATORS:
            row[spec.key] = series_by_key[spec.key].get(year)
        rows.append(row)

    return pd.DataFrame(rows)


def save_cache(
    df: pd.DataFrame,
    frequency: Frequency,
    imputation_log: List[ImputationRecord],
    source: str,
    cache_path: Path = CACHE_FILE,
) -> str:
    """Persist cleaned dataset and provenance metadata to local JSON cache."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = _utc_now_iso()
    payload = {
        "source": source,
        "country": WORLD_BANK_COUNTRY,
        "frequency": frequency,
        "last_updated": timestamp,
        "columns": list(df.columns),
        "records": df.to_dict(orient="records"),
        "imputation_log": [rec.model_dump() for rec in imputation_log],
    }
    cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return timestamp


def load_cache(
    cache_path: Path = CACHE_FILE,
) -> Optional[Tuple[pd.DataFrame, Frequency, List[ImputationRecord], str, str]]:
    """Load cached dataset if present and valid."""
    if not cache_path.exists():
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        df = pd.DataFrame(payload["records"])
        frequency: Frequency = payload.get("frequency", "annual")
        imputation_log = [ImputationRecord(**item) for item in payload.get("imputation_log", [])]
        source = str(payload.get("source", "World Bank Open Data API (Cached)"))
        last_updated = str(payload.get("last_updated", _utc_now_iso()))
        return df, frequency, imputation_log, source, last_updated
    except Exception as exc:
        logger.warning("Failed to read local cache %s: %s", cache_path, exc)
        return None


def load_fallback_csv(
    fallback_path: Path = FALLBACK_CSV,
) -> Tuple[pd.DataFrame, Frequency, List[ImputationRecord], str, str]:
    """Load bundled historical Indonesia macro CSV fallback snapshot."""
    if not fallback_path.exists():
        raise FileNotFoundError(f"Bundled fallback snapshot not found at {fallback_path}")
    raw_df = pd.read_csv(fallback_path)
    cleaned, frequency, imputation_log = clean_macro_dataframe(raw_df, period_col="period")
    mtime = datetime.fromtimestamp(fallback_path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()
    return (
        cleaned,
        frequency,
        imputation_log,
        "Bundled World Bank Snapshot (Offline Fallback CSV)",
        mtime,
    )


def refresh_default_dataset(
    cache_path: Path = CACHE_FILE,
    fallback_path: Path = FALLBACK_CSV,
    update_fallback: bool = False,
) -> Tuple[pd.DataFrame, Frequency, List[ImputationRecord], str, str, bool]:
    """
    Attempt live fetch from World Bank Open Data API; fall back cleanly to bundled snapshot if offline.
    Returns: (df, frequency, imputation_log, source, last_updated, used_live_api)
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        raw_df = fetch_all_world_bank_indicators()
        cleaned, frequency, imputation_log = clean_macro_dataframe(raw_df, period_col="period")
        source = "World Bank Open Data API (IDN)"
        timestamp = save_cache(cleaned, frequency, imputation_log, source=source, cache_path=cache_path)
        if update_fallback:
            raw_df.to_csv(fallback_path, index=False)
        return cleaned, frequency, imputation_log, source, timestamp, True
    except Exception as exc:
        logger.warning("Live World Bank API refresh failed (%s); falling back to bundled CSV.", exc)
        cleaned, frequency, imputation_log, source, timestamp = load_fallback_csv(fallback_path)
        save_cache(cleaned, frequency, imputation_log, source=source, cache_path=cache_path)
        return cleaned, frequency, imputation_log, source, timestamp, False


def load_or_initialize_default_dataset(
    cache_path: Path = CACHE_FILE,
    fallback_path: Path = FALLBACK_CSV,
) -> Tuple[pd.DataFrame, Frequency, List[ImputationRecord], str, str]:
    """Load local cache if available; otherwise fetch live from World Bank API with fallback."""
    cached = load_cache(cache_path)
    if cached is not None:
        return cached
    cleaned, frequency, imputation_log, source, timestamp, _ = refresh_default_dataset(
        cache_path=cache_path,
        fallback_path=fallback_path,
    )
    return cleaned, frequency, imputation_log, source, timestamp
