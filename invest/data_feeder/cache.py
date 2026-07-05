"""JSON value cache for metric feeder outputs."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

from invest.config import DATA_DIR
from invest.data_feeder.registry import MetricDefinition
from invest.io import atomic_write_json


VALUE_CACHE_PATH = DATA_DIR / "data_feeder" / "value_cache.json"


def is_missing_value(value: Any) -> bool:
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except Exception:
        pass
    if isinstance(value, str):
        return value.strip() in {"", "NaN", "nan", "None", "null", "—", "--", "N/A"}
    return False


def json_safe(value: Any) -> Any:
    if is_missing_value(value):
        return None
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, np.datetime64):
        if np.isnat(value):
            return None
        return pd.Timestamp(value).isoformat()
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        val = float(value)
        return val if np.isfinite(val) else None
    if isinstance(value, float):
        return value if np.isfinite(value) else None
    return value


class MetricValueCache:
    """Append-friendly cache keyed by as-of date, ticker, and metric key."""

    def __init__(self, path: Path = VALUE_CACHE_PATH):
        self.path = Path(path)
        self.payload: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text())
            if isinstance(raw, dict):
                raw.setdefault("schema_version", 1)
                raw.setdefault("as_of", {})
                return raw
        except Exception:
            pass
        return {"schema_version": 1, "as_of": {}}

    def set_value(
        self,
        *,
        as_of: str,
        ticker: str,
        metric: str,
        value: Any,
        source: str,
    ) -> None:
        asof_bucket = self.payload.setdefault("as_of", {}).setdefault(as_of, {})
        ticker_bucket = asof_bucket.setdefault(str(ticker).upper(), {})
        ticker_bucket[str(metric)] = {
            "value": json_safe(value),
            "source": source,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def set_many_from_frame(
        self,
        frame: pd.DataFrame,
        definitions: Iterable[MetricDefinition],
        *,
        as_of: str,
        ticker_col: str = "Ticker",
    ) -> int:
        if frame is None or frame.empty or ticker_col not in frame.columns:
            return 0
        count = 0
        for _, row in frame.iterrows():
            ticker = str(row.get(ticker_col) or "").upper().strip()
            if not ticker:
                continue
            for definition in definitions:
                if definition.key not in frame.columns:
                    continue
                value = row.get(definition.key)
                if is_missing_value(value):
                    continue
                self.set_value(
                    as_of=as_of,
                    ticker=ticker,
                    metric=definition.key,
                    value=value,
                    source=definition.source,
                )
                count += 1
        return count

    def stats(self, as_of: str | None = None) -> dict[str, Any]:
        buckets = self.payload.get("as_of") or {}
        if as_of:
            ticker_count = len(buckets.get(as_of) or {})
            value_count = sum(len(metrics or {}) for metrics in (buckets.get(as_of) or {}).values())
        else:
            ticker_count = len({ticker for bucket in buckets.values() for ticker in (bucket or {}).keys()})
            value_count = sum(
                len(metrics or {})
                for bucket in buckets.values()
                for metrics in (bucket or {}).values()
            )
        try:
            cache_path = str(self.path.relative_to(DATA_DIR))
        except ValueError:
            cache_path = self.path.name
        return {
            "path": cache_path,
            "as_of_count": len(buckets),
            "ticker_count": ticker_count,
            "value_count": value_count,
        }

    def write(self) -> None:
        atomic_write_json(self.path, self.payload, indent=2)
