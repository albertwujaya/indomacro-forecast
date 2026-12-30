"""Live USD/IDR spot exchange rate ingestion with YTD average and resilient fallbacks.

Primary source : Frankfurter API (European Central Bank daily reference rates, keyless)
Fallback source: ExchangeRate-API Open Access (open.er-api.com, keyless)
Offline backup : data/cache_fx_spot.json (last known snapshot)
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx

from app.config import DATA_DIR
from app.schemas import FxSpotPoint, LiveFxSpotResponse

logger = logging.getLogger(__name__)

FX_CACHE_FILE = DATA_DIR / "cache_fx_spot.json"
FX_TTL_SECONDS = 900  # 15 minutes in-memory TTL

_memory_cache: Optional[Tuple[float, LiveFxSpotResponse]] = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _fetch_frankfurter_ytd(timeout: float = 10.0) -> Dict[str, object]:
    """Fetch current calendar year daily USD->IDR rates from Frankfurter (ECB)."""
    now = datetime.now(timezone.utc)
    year = now.year
    today_str = now.strftime("%Y-%m-%d")
    url = f"https://api.frankfurter.dev/v1/{year}-01-01..{today_str}?base=USD&symbols=IDR"
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        payload = resp.json()

    rates_map = payload.get("rates")
    if not isinstance(rates_map, dict) or not rates_map:
        raise ValueError("Frankfurter API returned empty rates payload.")

    sorted_dates = sorted(rates_map.keys())
    all_points: List[Tuple[str, float]] = []
    for dt in sorted_dates:
        entry = rates_map[dt]
        if isinstance(entry, dict) and entry.get("IDR") is not None:
            all_points.append((dt, float(entry["IDR"])))

    if not all_points:
        raise ValueError("Frankfurter API returned no IDR observations.")

    as_of_date, spot_rate = all_points[-1]
    year_prefix = f"{year}-"
    ytd_vals = [val for dt, val in all_points if dt.startswith(year_prefix)]
    if not ytd_vals:
        ytd_vals = [val for _, val in all_points]

    ytd_avg = sum(ytd_vals) / len(ytd_vals)

    # Approximate 30-calendar-day (~21 trading day) percentage change
    change_30d_pct: Optional[float] = None
    if len(all_points) >= 15:
        lookback_idx = max(0, len(all_points) - 22)
        ref_rate = all_points[lookback_idx][1]
        if ref_rate > 0:
            change_30d_pct = round(((spot_rate / ref_rate) - 1.0) * 100.0, 2)

    recent_history = [
        FxSpotPoint(date=dt, rate=round(val, 2)) for dt, val in all_points[-30:]
    ]

    return {
        "spot_rate": round(spot_rate, 2),
        "as_of_date": as_of_date,
        "ytd_year": year,
        "ytd_average": round(ytd_avg, 2),
        "ytd_observations": len(ytd_vals),
        "change_30d_pct": change_30d_pct,
        "source": "Frankfurter API (ECB Reference Rates)",
        "is_cached_fallback": False,
        "recent_history": recent_history,
    }


def _fetch_open_er_api(timeout: float = 10.0) -> Dict[str, object]:
    """Secondary keyless fallback via ExchangeRate-API Open Access."""
    url = "https://open.er-api.com/v6/latest/USD"
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        payload = resp.json()

    if payload.get("result") != "success" or "IDR" not in payload.get("rates", {}):
        raise ValueError("open.er-api returned invalid payload.")

    spot_rate = float(payload["rates"]["IDR"])
    now = datetime.now(timezone.utc)
    as_of_date = now.strftime("%Y-%m-%d")
    return {
        "spot_rate": round(spot_rate, 2),
        "as_of_date": as_of_date,
        "ytd_year": now.year,
        "ytd_average": None,
        "ytd_observations": 0,
        "change_30d_pct": None,
        "source": "ExchangeRate-API (Open Access Spot)",
        "is_cached_fallback": False,
        "recent_history": [FxSpotPoint(date=as_of_date, rate=round(spot_rate, 2))],
    }


def _build_response(
    raw: Dict[str, object],
    wb_latest_period: Optional[str],
    wb_latest_rate: Optional[float],
    fetched_at: Optional[str] = None,
) -> LiveFxSpotResponse:
    spot = float(raw["spot_rate"])
    spread_idr: Optional[float] = None
    spread_pct: Optional[float] = None
    if wb_latest_rate is not None and wb_latest_rate > 0:
        spread_idr = round(spot - wb_latest_rate, 2)
        spread_pct = round(((spot / wb_latest_rate) - 1.0) * 100.0, 2)

    return LiveFxSpotResponse(
        pair="USD/IDR",
        spot_rate=round(spot, 2),
        as_of_date=str(raw["as_of_date"]),
        fetched_at=fetched_at or _utc_now_iso(),
        source=str(raw["source"]),
        is_cached_fallback=bool(raw.get("is_cached_fallback", False)),
        ytd_year=int(raw["ytd_year"]),
        ytd_average=float(raw["ytd_average"]) if raw.get("ytd_average") is not None else None,
        ytd_observations=int(raw.get("ytd_observations", 0)),
        change_30d_pct=float(raw["change_30d_pct"]) if raw.get("change_30d_pct") is not None else None,
        wb_latest_period=wb_latest_period,
        wb_latest_annual_avg=round(wb_latest_rate, 2) if wb_latest_rate is not None else None,
        spread_vs_wb_idr=spread_idr,
        spread_vs_wb_pct=spread_pct,
        recent_history=list(raw.get("recent_history", [])),
    )


def _save_disk_cache(resp: LiveFxSpotResponse, cache_path: Path = FX_CACHE_FILE) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(resp.model_dump_json(indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("Failed to persist FX spot cache: %s", exc)


def _load_disk_cache(cache_path: Path = FX_CACHE_FILE) -> Optional[LiveFxSpotResponse]:
    if not cache_path.exists():
        return None
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        data["is_cached_fallback"] = True
        return LiveFxSpotResponse(**data)
    except Exception:
        return None


def get_live_usd_idr(
    wb_latest_period: Optional[str] = None,
    wb_latest_rate: Optional[float] = None,
    force_refresh: bool = False,
    cache_path: Path = FX_CACHE_FILE,
) -> LiveFxSpotResponse:
    """Return live USD/IDR spot + YTD average, using 15-minute memory cache and offline fallback."""
    global _memory_cache

    if not force_refresh and _memory_cache is not None:
        cached_at, cached_resp = _memory_cache
        if (time.monotonic() - cached_at) < FX_TTL_SECONDS:
            return cached_resp

    raw: Optional[Dict[str, object]] = None
    try:
        raw = _fetch_frankfurter_ytd()
    except Exception as exc:
        logger.warning("Frankfurter FX API failed (%s); trying open.er-api fallback.", exc)
        try:
            raw = _fetch_open_er_api()
        except Exception as exc2:
            logger.warning("open.er-api FX fallback failed (%s); checking local disk cache.", exc2)

    if raw is not None:
        resp = _build_response(raw, wb_latest_period=wb_latest_period, wb_latest_rate=wb_latest_rate)
        _save_disk_cache(resp, cache_path=cache_path)
        _memory_cache = (time.monotonic(), resp)
        return resp

    disk_cached = _load_disk_cache(cache_path=cache_path)
    if disk_cached is not None:
        return disk_cached

    # Last-resort synthetic fallback anchored to World Bank latest annual average
    fallback_rate = round(wb_latest_rate or 16477.87, 2)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return LiveFxSpotResponse(
        pair="USD/IDR",
        spot_rate=fallback_rate,
        as_of_date=wb_latest_period or today_str,
        fetched_at=_utc_now_iso(),
        source="World Bank Annual Average Fallback (FX API Offline)",
        is_cached_fallback=True,
        ytd_year=datetime.now(timezone.utc).year,
        ytd_average=None,
        ytd_observations=0,
        change_30d_pct=None,
        wb_latest_period=wb_latest_period,
        wb_latest_annual_avg=wb_latest_rate,
        spread_vs_wb_idr=0.0,
        spread_vs_wb_pct=0.0,
        recent_history=[],
    )


def clear_fx_memory_cache() -> None:
    global _memory_cache
    _memory_cache = None
