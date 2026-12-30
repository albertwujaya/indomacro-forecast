"""In-memory and disk-backed dataset store for default and user-uploaded datasets."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from app.config import CACHE_FILE, FALLBACK_CSV, UPLOADS_DIR
from app.data.fetcher import load_or_initialize_default_dataset, refresh_default_dataset
from app.data.processor import Frequency, build_indicator_metadata, clean_macro_dataframe, parse_uploaded_csv
from app.schemas import DatasetSummary, ImputationRecord, IndicatorMeta


@dataclass
class StoredDataset:
    dataset_id: str
    name: str
    source: str
    frequency: Frequency
    df: pd.DataFrame
    imputation_log: List[ImputationRecord]
    last_updated: str
    is_custom: bool = False
    version: int = 1
    cache: Dict[str, Any] = field(default_factory=dict)

    @property
    def summary(self) -> DatasetSummary:
        indicator_cols = [c for c in self.df.columns if c != "period"]
        return DatasetSummary(
            dataset_id=self.dataset_id,
            name=self.name,
            source=self.source,
            frequency=self.frequency,
            start_period=str(self.df["period"].iloc[0]),
            end_period=str(self.df["period"].iloc[-1]),
            row_count=int(len(self.df)),
            indicator_count=len(indicator_cols),
            last_updated=self.last_updated,
            is_custom=self.is_custom,
        )

    def indicator_metadata(self) -> List[IndicatorMeta]:
        key = f"meta_v{self.version}"
        if key not in self.cache:
            self.cache[key] = build_indicator_metadata(self.df, self.frequency)
        return self.cache[key]


class DatasetStore:
    """Manages the default World Bank dataset and custom uploaded BPS/BI datasets."""

    def __init__(
        self,
        cache_path: Path = CACHE_FILE,
        fallback_path: Path = FALLBACK_CSV,
        uploads_dir: Path = UPLOADS_DIR,
    ) -> None:
        self._cache_path = cache_path
        self._fallback_path = fallback_path
        self._uploads_dir = uploads_dir
        self._datasets: Dict[str, StoredDataset] = {}

    def initialize(self) -> None:
        df, frequency, imputation_log, source, last_updated = load_or_initialize_default_dataset(
            cache_path=self._cache_path,
            fallback_path=self._fallback_path,
        )
        self._datasets["default"] = StoredDataset(
            dataset_id="default",
            name="Indonesia Macro (World Bank, Annual)",
            source=source,
            frequency=frequency,
            df=df,
            imputation_log=imputation_log,
            last_updated=last_updated,
            is_custom=False,
        )
        self._load_persisted_uploads()

    def _load_persisted_uploads(self) -> None:
        if not self._uploads_dir.exists():
            return
        for meta_path in sorted(self._uploads_dir.glob("*.meta.json")):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                csv_path = self._uploads_dir / f"{meta['dataset_id']}.csv"
                if not csv_path.exists():
                    continue
                raw_df = pd.read_csv(csv_path)
                cleaned, frequency, imputation_log = clean_macro_dataframe(raw_df, period_col="period")
                self._datasets[meta["dataset_id"]] = StoredDataset(
                    dataset_id=meta["dataset_id"],
                    name=meta["name"],
                    source=meta["source"],
                    frequency=frequency,
                    df=cleaned,
                    imputation_log=imputation_log,
                    last_updated=meta["last_updated"],
                    is_custom=True,
                )
            except Exception:
                continue

    def list_summaries(self) -> List[DatasetSummary]:
        if "default" not in self._datasets:
            self.initialize()
        ordered = [self._datasets["default"]] + [
            ds for k, ds in self._datasets.items() if k != "default"
        ]
        return [ds.summary for ds in ordered]

    def get(self, dataset_id: str = "default") -> StoredDataset:
        if "default" not in self._datasets:
            self.initialize()
        if dataset_id not in self._datasets:
            raise KeyError(f"Unknown dataset_id '{dataset_id}'.")
        return self._datasets[dataset_id]

    def refresh_default(self) -> Tuple[StoredDataset, bool]:
        df, frequency, imputation_log, source, last_updated, used_live = refresh_default_dataset(
            cache_path=self._cache_path,
            fallback_path=self._fallback_path,
        )
        prev_version = self._datasets["default"].version if "default" in self._datasets else 0
        ds = StoredDataset(
            dataset_id="default",
            name="Indonesia Macro (World Bank, Annual)",
            source=source,
            frequency=frequency,
            df=df,
            imputation_log=imputation_log,
            last_updated=last_updated,
            is_custom=False,
            version=prev_version + 1,
        )
        self._datasets["default"] = ds
        return ds, used_live

    def register_upload(
        self,
        raw_bytes: bytes,
        filename: str,
        display_name: Optional[str] = None,
    ) -> Tuple[StoredDataset, List[str]]:
        cleaned, frequency, imputation_log, warnings = parse_uploaded_csv(raw_bytes, filename)
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", Path(filename).stem.lower()).strip("-")[:24] or "custom"
        dataset_id = f"custom-{slug}-{uuid.uuid4().hex[:6]}"
        label = display_name.strip() if display_name and display_name.strip() else f"{Path(filename).stem} ({frequency.title()})"
        now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

        self._uploads_dir.mkdir(parents=True, exist_ok=True)
        cleaned.to_csv(self._uploads_dir / f"{dataset_id}.csv", index=False)
        meta = {
            "dataset_id": dataset_id,
            "name": label,
            "source": f"Custom Upload ({filename})",
            "frequency": frequency,
            "last_updated": now_iso,
        }
        (self._uploads_dir / f"{dataset_id}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

        ds = StoredDataset(
            dataset_id=dataset_id,
            name=label,
            source=meta["source"],
            frequency=frequency,
            df=cleaned,
            imputation_log=imputation_log,
            last_updated=now_iso,
            is_custom=True,
        )
        self._datasets[dataset_id] = ds
        return ds, warnings


dataset_store = DatasetStore()
