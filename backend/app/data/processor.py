"""Data cleaning, temporal normalization, imputation, and CSV validation."""

from __future__ import annotations

import io
import re
from typing import Any, Dict, List, Literal, Tuple

import numpy as np
import pandas as pd

from app.config import CORE_INDICATORS, INDICATOR_BY_KEY
from app.schemas import ImputationRecord, IndicatorMeta

Frequency = Literal["annual", "quarterly", "monthly"]

ANNUAL_RE = re.compile(r"^\d{4}$")
QUARTERLY_RE = re.compile(r"^(\d{4})[- ]?[Qq]([1-4])$")
MONTHLY_RE = re.compile(r"^(\d{4})-(\d{2})$")
DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def normalize_period_label(raw: Any) -> Tuple[str, Frequency, int]:
    """Normalize a period string into canonical label, frequency, and sortable integer key."""
    text = str(raw).strip()
    if not text:
        raise ValueError("Empty period value encountered.")

    if ANNUAL_RE.match(text):
        year = int(text)
        return f"{year:04d}", "annual", year * 100

    q_match = QUARTERLY_RE.match(text)
    if q_match:
        year, quarter = int(q_match.group(1)), int(q_match.group(2))
        return f"{year:04d}-Q{quarter}", "quarterly", year * 100 + quarter

    m_match = MONTHLY_RE.match(text)
    if m_match:
        year, month = int(m_match.group(1)), int(m_match.group(2))
        if not 1 <= month <= 12:
            raise ValueError(f"Invalid month in period '{text}'.")
        return f"{year:04d}-{month:02d}", "monthly", year * 100 + month

    d_match = DATE_RE.match(text)
    if d_match:
        year, month, _ = int(d_match.group(1)), int(d_match.group(2)), int(d_match.group(3))
        if not 1 <= month <= 12:
            raise ValueError(f"Invalid month in date '{text}'.")
        return f"{year:04d}-{month:02d}", "monthly", year * 100 + month

    # Attempt float year strings like "2020.0"
    try:
        as_float = float(text)
        if as_float.is_integer() and 1900 <= int(as_float) <= 2100:
            year = int(as_float)
            return f"{year:04d}", "annual", year * 100
    except ValueError:
        pass

    raise ValueError(
        f"Unsupported period format '{text}'. Use YYYY (annual), YYYY-Q1..Q4 (quarterly), or YYYY-MM / YYYY-MM-DD (monthly)."
    )


def generate_future_periods(last_period: str, frequency: Frequency, horizon: int) -> List[str]:
    """Generate chronologically sequential future period labels."""
    future: List[str] = []
    if frequency == "annual":
        year = int(last_period)
        for step in range(1, horizon + 1):
            future.append(f"{year + step:04d}")
    elif frequency == "quarterly":
        match = QUARTERLY_RE.match(last_period)
        if not match:
            raise ValueError(f"Invalid quarterly period '{last_period}'")
        year, quarter = int(match.group(1)), int(match.group(2))
        for _ in range(horizon):
            quarter += 1
            if quarter > 4:
                quarter = 1
                year += 1
            future.append(f"{year:04d}-Q{quarter}")
    else:
        match = MONTHLY_RE.match(last_period)
        if not match:
            raise ValueError(f"Invalid monthly period '{last_period}'")
        year, month = int(match.group(1)), int(match.group(2))
        for _ in range(horizon):
            month += 1
            if month > 12:
                month = 1
                year += 1
            future.append(f"{year:04d}-{month:02d}")
    return future


def clean_macro_dataframe(
    df: pd.DataFrame,
    period_col: str = "period",
) -> Tuple[pd.DataFrame, Frequency, List[ImputationRecord]]:
    """
    Validate, chronologically sort, deduplicate, and impute missing numeric values.

    Imputation policy (documented & audited):
    - Drops trailing rows where ALL indicators are missing (e.g., unpublished current year).
    - Internal gaps: linear time interpolation.
    - Leading gaps: backward fill from earliest valid observation.
    - Trailing gaps (single indicator lags): forward fill (carry-last-observation).
    Every imputed cell is logged in `imputation_log` for transparency.
    """
    if period_col not in df.columns:
        raise ValueError(f"Missing required period column '{period_col}'.")

    work = df.copy()
    parsed = [normalize_period_label(v) for v in work[period_col].tolist()]
    frequencies = {item[1] for item in parsed}
    if len(frequencies) > 1:
        raise ValueError(
            f"Mixed temporal frequencies detected ({sorted(frequencies)}). Please upload a single-frequency series."
        )
    frequency: Frequency = parsed[0][1]

    work["period"] = [item[0] for item in parsed]
    work["_sort_key"] = [item[2] for item in parsed]
    work = work.sort_values("_sort_key").drop_duplicates(subset=["period"], keep="last").reset_index(drop=True)

    value_cols = [c for c in work.columns if c not in {period_col, "period", "_sort_key"}]
    if not value_cols:
        raise ValueError("Dataset must contain at least one numeric indicator column.")

    for col in value_cols:
        work[col] = pd.to_numeric(work[col], errors="coerce")

    # Drop columns that are 100% NaN
    non_empty_cols = [c for c in value_cols if work[c].notna().sum() >= 3]
    if not non_empty_cols:
        raise ValueError("No indicator columns contain at least 3 valid numeric observations.")

    work = work[["period", "_sort_key"] + non_empty_cols]

    # Drop rows where ALL indicator values are missing
    all_missing_mask = work[non_empty_cols].isna().all(axis=1)
    work = work.loc[~all_missing_mask].reset_index(drop=True)

    if len(work) < 8:
        raise ValueError(
            f"Dataset requires at least 8 chronological observations for reliable time-series modeling (got {len(work)})."
        )

    imputation_log: List[ImputationRecord] = []
    for col in non_empty_cols:
        original_series = work[col].copy()
        missing_idx = original_series[original_series.isna()].index.tolist()
        if not missing_idx:
            continue

        first_valid = original_series.first_valid_index()
        last_valid = original_series.last_valid_index()

        # Step 1: linear interpolation for interior gaps
        interpolated = original_series.interpolate(method="linear", limit_area="inside")
        # Step 2: edge fills (ffill for trailing lags, bfill for leading missing years)
        filled = interpolated.ffill().bfill()

        for idx in missing_idx:
            if first_valid is not None and idx < first_valid:
                method = "backward_fill (leading edge)"
            elif last_valid is not None and idx > last_valid:
                method = "forward_fill (trailing publication lag)"
            else:
                method = "linear_interpolation (interior gap)"
            val = float(filled.iloc[idx])
            imputation_log.append(
                ImputationRecord(
                    indicator=col,
                    period=str(work.loc[idx, "period"]),
                    method=method,
                    imputed_value=round(val, 4),
                )
            )
        work[col] = filled

    cleaned = work[["period"] + non_empty_cols].copy()
    return cleaned, frequency, imputation_log


def _humanize_column_name(col: str) -> str:
    return col.replace("_", " ").strip().title()


def _infer_unit(col: str) -> str:
    lower = col.lower()
    if "idr" in lower or "exchange" in lower or "kurs" in lower:
        return "IDR/USD"
    if "usd" in lower or "capita" in lower:
        return "USD"
    if "gdp" in lower and ("pct" in lower or "share" in lower or "export" in lower or "import" in lower or "fdi" in lower):
        return "% of GDP"
    if any(tok in lower for tok in ("rate", "growth", "inflation", "cpi", "ihk", "pct", "unemployment", "bi_rate")):
        return "%"
    return "index"


def build_indicator_metadata(df: pd.DataFrame, frequency: Frequency) -> List[IndicatorMeta]:
    """Build rich indicator metadata and descriptive stats from a cleaned dataframe."""
    metas: List[IndicatorMeta] = []
    yoy_lag = 1 if frequency == "annual" else (4 if frequency == "quarterly" else 12)

    cols = [c for c in df.columns if c != "period"]
    for col in cols:
        series = df[col].astype(float)
        latest_val = float(series.iloc[-1])
        latest_period = str(df["period"].iloc[-1])
        yoy_delta = None
        if len(series) > yoy_lag:
            yoy_delta = round(float(series.iloc[-1] - series.iloc[-1 - yoy_lag]), 4)

        spec = INDICATOR_BY_KEY.get(col)
        if spec:
            metas.append(
                IndicatorMeta(
                    key=spec.key,
                    wb_code=spec.wb_code,
                    name=spec.name,
                    short_name=spec.short_name,
                    unit=spec.unit,
                    category=spec.category,
                    description=spec.description,
                    decimals=spec.decimals,
                    higher_is_better=spec.higher_is_better,
                    latest_period=latest_period,
                    latest_value=round(latest_val, 4),
                    yoy_delta=yoy_delta,
                    min_value=round(float(series.min()), 4),
                    max_value=round(float(series.max()), 4),
                    observations=int(len(series)),
                )
            )
        else:
            unit = _infer_unit(col)
            lower = col.lower()
            higher_better = not any(w in lower for w in ("inflation", "cpi", "ihk", "unemployment", "exchange", "kurs"))
            metas.append(
                IndicatorMeta(
                    key=col,
                    wb_code=None,
                    name=_humanize_column_name(col),
                    short_name=_humanize_column_name(col)[:22],
                    unit=unit,
                    category="Custom BPS / BI Series",
                    description=f"User-uploaded macroeconomic indicator '{col}'.",
                    decimals=0 if unit in ("IDR/USD", "USD") else 2,
                    higher_is_better=higher_better,
                    latest_period=latest_period,
                    latest_value=round(latest_val, 4),
                    yoy_delta=yoy_delta,
                    min_value=round(float(series.min()), 4),
                    max_value=round(float(series.max()), 4),
                    observations=int(len(series)),
                )
            )
    return metas


def parse_uploaded_csv(
    raw_bytes: bytes,
    filename: str,
) -> Tuple[pd.DataFrame, Frequency, List[ImputationRecord], List[str]]:
    """
    Strictly validate and parse an uploaded CSV file (BPS / Bank Indonesia format).
    """
    warnings: List[str] = []
    if not raw_bytes:
        raise ValueError("Uploaded CSV file is empty.")
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise ValueError("Uploaded CSV exceeds maximum allowed size of 5 MB.")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV file must be UTF-8 encoded.") from exc

    try:
        raw_df = pd.read_csv(io.StringIO(text))
    except Exception as exc:
        raise ValueError(f"Failed to parse CSV '{filename}': {exc}") from exc

    if raw_df.empty:
        raise ValueError("CSV contains no data rows.")

    # Normalize column headers to snake_case
    normalized_cols: Dict[str, str] = {}
    for col in raw_df.columns:
        clean_col = re.sub(r"[^a-zA-Z0-9]+", "_", str(col).strip().lower()).strip("_")
        normalized_cols[col] = clean_col
    raw_df = raw_df.rename(columns=normalized_cols)

    # Identify period column
    period_candidates = ["period", "date", "year", "quarter", "month", "time"]
    period_col = next((c for c in period_candidates if c in raw_df.columns), None)
    if period_col is None:
        raise ValueError(
            "CSV must include a time column named one of: 'period', 'date', 'year', 'quarter', 'month', or 'time'."
        )

    indicator_cols = [c for c in raw_df.columns if c != period_col]
    if not indicator_cols:
        raise ValueError("CSV must contain at least one numeric indicator column alongside the period column.")

    # Warn about non-numeric columns dropped
    dropped_non_numeric: List[str] = []
    valid_cols: List[str] = [period_col]
    for col in indicator_cols:
        coerced = pd.to_numeric(raw_df[col], errors="coerce")
        valid_ratio = coerced.notna().mean()
        if valid_ratio < 0.5:
            dropped_non_numeric.append(col)
        else:
            valid_cols.append(col)

    if dropped_non_numeric:
        warnings.append(
            f"Ignored non-numeric or mostly empty columns: {', '.join(dropped_non_numeric)}."
        )

    if len(valid_cols) <= 1:
        raise ValueError(
            "No valid numeric indicator columns found (each indicator column must have >= 50% valid numbers)."
        )

    cleaned, frequency, imputation_log = clean_macro_dataframe(raw_df[valid_cols], period_col=period_col)

    # Check chronological monotonicity / duplicates info
    if len(raw_df) != len(cleaned):
        warnings.append(
            f"Normalized from {len(raw_df)} raw rows to {len(cleaned)} clean chronological periods."
        )

    # Mention core indicator alignment
    core_keys = {spec.key for spec in CORE_INDICATORS}
    matched_core = [c for c in cleaned.columns if c in core_keys]
    if matched_core:
        warnings.append(f"Matched standard Indonesian indicator keys: {', '.join(matched_core)}.")

    return cleaned, frequency, imputation_log, warnings
