"""Build feeder diagnostics and cache artifacts."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import pandas as pd

from invest.config import DATA_DIR, PUBLIC_DATA
from invest.data_feeder.cache import VALUE_CACHE_PATH, MetricValueCache, is_missing_value
from invest.data_feeder.registry import (
    NON_METRIC_KEYS,
    MetricDefinition,
    MetricRegistry,
    load_metric_registry,
)
from invest.data_feeder.replacements import apply_ticker_replacements, score_ticker_replacements
from invest.io import atomic_write_json


DATA_FEEDER_LATEST_PATH = DATA_DIR / "data_feeder" / "latest.json"
DATA_FEEDER_PUBLIC_PATH = PUBLIC_DATA / "data-feeder.json"


def _symbol(value: Any) -> str:
    return str(value or "").upper().strip()


def _missing_mask(series: pd.Series) -> pd.Series:
    if series.empty:
        return pd.Series(dtype=bool)
    mask = series.isna()
    if series.dtype == object:
        stripped = series.astype(str).str.strip()
        mask = mask | stripped.isin({"", "NaN", "nan", "None", "null", "--", "N/A"})
    return mask


def _coverage_pct(series: pd.Series, row_count: int) -> float:
    if row_count <= 0:
        return 0.0
    return round((1.0 - float(_missing_mask(series).mean())) * 100.0, 2)


def _combine_frames(primary: pd.DataFrame, supplemental: pd.DataFrame) -> pd.DataFrame:
    if primary is None or primary.empty:
        return supplemental.copy() if supplemental is not None else pd.DataFrame()
    if supplemental is None or supplemental.empty or "Ticker" not in supplemental.columns:
        return primary.copy()

    out = primary.copy()
    if "Ticker" not in out.columns:
        return out
    out["Ticker"] = out["Ticker"].map(_symbol)

    supp = supplemental.copy()
    supp["Ticker"] = supp["Ticker"].map(_symbol)
    out = out.set_index("Ticker", drop=False)
    supp = supp.set_index("Ticker", drop=False)

    for col in supp.columns:
        if col == "Ticker":
            continue
        if col not in out.columns:
            out[col] = pd.NA
        aligned = supp[col].reindex(out.index)
        missing = _missing_mask(out[col])
        values_to_assign = aligned.loc[missing]
        non_null_values = values_to_assign.dropna()
        if not non_null_values.empty:
            if out[col].dtype != object:
                out[col] = out[col].astype("object")
            out.loc[non_null_values.index, col] = non_null_values.astype("object")

    return out.reset_index(drop=True)


def _metric_coverage(
    frame: pd.DataFrame,
    registry: MetricRegistry,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    metric_rows: list[dict[str, Any]] = []
    source_stats: dict[str, dict[str, float]] = {}
    row_count = int(len(frame.index)) if frame is not None else 0
    fallback_sources = {"price_history_derived", "factor_derived"}

    for definition in registry.definitions:
        present = frame is not None and definition.key in frame.columns
        if present:
            series = frame[definition.key]
            missing_count = int(_missing_mask(series).sum())
            coverage = _coverage_pct(series, row_count)
        else:
            missing_count = row_count
            coverage = 0.0

        fallback_available = bool(definition.yfinance) or definition.source in fallback_sources
        if present and missing_count:
            missing_reason = "partial_values_missing"
        elif present:
            missing_reason = None
        elif definition.yfinance:
            missing_reason = "not_in_frame_yfinance_fallback_available"
        elif definition.source == "price_history_derived":
            missing_reason = "not_in_frame_price_history_fallback_available"
        elif definition.source == "factor_derived":
            missing_reason = "not_in_frame_factor_derivation_available"
        elif definition.source == "quant_result":
            missing_reason = "not_in_frame_run_quant_snapshot_to_materialize"
        else:
            missing_reason = "not_in_frame"

        row = {
            "metric": definition.key,
            "label": definition.label,
            "category": definition.category,
            "source": definition.source,
            "present": bool(present),
            "required": bool(definition.required),
            "fallback_available": fallback_available,
            "missing_reason": missing_reason,
            "coverage_pct": coverage,
            "missing_count": missing_count,
        }
        metric_rows.append(row)

        stat = source_stats.setdefault(
            definition.source,
            {"metric_count": 0, "present_count": 0, "coverage_sum": 0.0},
        )
        stat["metric_count"] += 1
        stat["present_count"] += 1 if present else 0
        stat["coverage_sum"] += coverage

    source_summary = {
        source: {
            "metric_count": int(stat["metric_count"]),
            "present_count": int(stat["present_count"]),
            "average_coverage_pct": round(
                stat["coverage_sum"] / max(1, stat["metric_count"]), 2
            ),
        }
        for source, stat in sorted(source_stats.items())
    }
    metric_rows.sort(key=lambda row: (row["coverage_pct"], not row["required"], row["metric"]))
    return metric_rows, source_summary


def _stock_missingness(
    frame: pd.DataFrame,
    definitions: Iterable[MetricDefinition],
) -> list[dict[str, Any]]:
    if frame is None or frame.empty or "Ticker" not in frame.columns:
        return []
    keys = [definition.key for definition in definitions if definition.key in frame.columns]
    if not keys:
        return []

    rows: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        ticker = _symbol(row.get("Ticker"))
        if not ticker:
            continue
        missing = sum(1 for key in keys if is_missing_value(row.get(key)))
        rows.append(
            {
                "ticker": ticker,
                "missing_count": int(missing),
                "metric_count": int(len(keys)),
                "missing_pct": round((missing / max(1, len(keys))) * 100.0, 2),
            }
        )
    rows.sort(key=lambda item: (-item["missing_pct"], -item["missing_count"], item["ticker"]))
    return rows


def _frame_tickers(frame: pd.DataFrame) -> list[str]:
    if frame is None or frame.empty or "Ticker" not in frame.columns:
        return []
    return [_symbol(ticker) for ticker in frame["Ticker"] if _symbol(ticker)]


def build_data_feeder_snapshot(
    frame: pd.DataFrame | None = None,
    *,
    tickers: Iterable[str] | None = None,
    as_of: str | None = None,
    registry: MetricRegistry | None = None,
    extra_metrics: Iterable[str] | None = None,
    metric_labels: Mapping[str, str] | None = None,
    include_core_registry: bool = True,
    fetch_yfinance: bool = False,
    refresh_yfinance: bool = False,
    yfinance_max_workers: int | None = None,
    fetch_price_history: bool = False,
    refresh_price_history: bool = False,
    price_history_period: str = "5y",
    replace_unusable_tickers: bool = True,
    cache_path: Path | None = None,
    write_cache: bool = True,
) -> dict[str, Any]:
    as_of = as_of or datetime.now(timezone.utc).date().isoformat()
    base = frame.copy() if frame is not None else pd.DataFrame()
    if "Ticker" not in base.columns and tickers:
        base = pd.DataFrame({"Ticker": [_symbol(t) for t in tickers if _symbol(t)]})

    ranked_quant_tickers = list(dict.fromkeys(_frame_tickers(base)))
    normalized_tickers = list(
        dict.fromkeys([_symbol(ticker) for ticker in (tickers or ranked_quant_tickers) if _symbol(ticker)])
    )
    original_tickers = list(dict.fromkeys(normalized_tickers or ranked_quant_tickers))

    ticker_replacements: list[dict[str, Any]] = []
    replacement_scoring_status = "not_applicable"
    if replace_unusable_tickers:
        base, normalized_tickers, ticker_replacements = apply_ticker_replacements(
            base,
            normalized_tickers,
        )
        if ticker_replacements:
            replacement_scoring_status = "not_scored_price_history_disabled"

    extra = list(extra_metrics or [])
    if not base.empty:
        extra.extend(str(col) for col in base.columns if str(col) not in NON_METRIC_KEYS)
    registry = registry or load_metric_registry(
        extra_metrics=extra,
        metric_labels=metric_labels,
        include_core=include_core_registry,
    )

    yf_errors: dict[str, str] = {}
    if fetch_yfinance or refresh_yfinance:
        from invest.data_feeder.yfinance_adapter import fetch_yfinance_metric_frame

        yf_tickers = normalized_tickers or _frame_tickers(base)
        workers = yfinance_max_workers
        if workers is None:
            workers = int(os.environ.get("DATA_FEEDER_YF_WORKERS", "4"))
        yf_frame, yf_errors = fetch_yfinance_metric_frame(
            yf_tickers,
            registry.definitions,
            refresh=refresh_yfinance,
            max_workers=workers,
        )
        base = _combine_frames(base, yf_frame)

    price_history_errors: dict[str, str] = {}
    if fetch_price_history or refresh_price_history:
        from invest.data_feeder.price_history_adapter import fetch_price_history_metric_frame

        price_tickers = normalized_tickers or _frame_tickers(base)
        price_frame, price_history_errors = fetch_price_history_metric_frame(
            price_tickers,
            registry.definitions,
            base_frame=base,
            fetch_live=fetch_price_history or refresh_price_history,
            refresh=refresh_price_history,
            period=price_history_period,
        )
        if ticker_replacements:
            ticker_replacements, rejected_replacements = score_ticker_replacements(
                ticker_replacements,
                price_frame,
            )
            replacement_scoring_status = "scored"
            if rejected_replacements and "Ticker" in base.columns:
                base = base.loc[
                    ~base["Ticker"].astype(str).str.upper().isin(rejected_replacements)
                ].copy()
                if price_frame is not None and not price_frame.empty and "Ticker" in price_frame.columns:
                    price_frame = price_frame.loc[
                        ~price_frame["Ticker"].astype(str).str.upper().isin(rejected_replacements)
                    ].copy()
                normalized_tickers = [
                    ticker for ticker in normalized_tickers if ticker not in rejected_replacements
                ]
        base = _combine_frames(base, price_frame)

    metric_rows, source_summary = _metric_coverage(base, registry)
    stock_rows = _stock_missingness(base, registry.definitions)

    cache_stats: dict[str, Any] = {"enabled": bool(write_cache)}
    if write_cache:
        cache = MetricValueCache(cache_path or VALUE_CACHE_PATH)
        cached_values = cache.set_many_from_frame(base, registry.definitions, as_of=as_of)
        cache.write()
        cache_stats.update(cache.stats(as_of=as_of))
        cache_stats["values_written_this_run"] = int(cached_values)

    present_metrics = [row for row in metric_rows if row["present"]]
    tracked_metrics = [row for row in metric_rows if row["present"] or row["required"]]
    coverage_avg = (
        round(sum(row["coverage_pct"] for row in tracked_metrics) / len(tracked_metrics), 2)
        if tracked_metrics
        else 0.0
    )

    status = "ok"
    if not present_metrics:
        status = "missing"
    elif coverage_avg < 50:
        status = "partial"

    coverage_tickers = list(dict.fromkeys(_frame_tickers(base)))
    ranked_quant_universe_count = len(ranked_quant_tickers)
    original_ticker_count = len(original_tickers)
    accepted_replacement_count = sum(
        1
        for item in ticker_replacements
        if (item.get("substitute_score") or {}).get("accepted") is True
    )
    net_added_count = len(set(coverage_tickers) - set(original_tickers))

    return {
        "schema_version": 1,
        "status": status,
        "as_of": as_of,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "registry_metric_count": int(len(registry.definitions)),
        "ticker_count": int(len(coverage_tickers)),
        "coverage_universe_ticker_count": int(len(coverage_tickers)),
        "ranked_quant_universe_count": int(ranked_quant_universe_count),
        "original_ticker_count": int(original_ticker_count),
        "replacement_count": int(len(ticker_replacements)),
        "accepted_replacement_count": int(accepted_replacement_count),
        "net_added_count": int(net_added_count),
        "replacement_scoring_status": replacement_scoring_status,
        "present_metric_count": int(len(present_metrics)),
        "average_metric_coverage_pct": coverage_avg,
        "source_summary": source_summary,
        "metric_coverage": metric_rows,
        "columns_most_missing": metric_rows[:40],
        "stocks_most_missing": stock_rows[:30],
        "ticker_replacements": ticker_replacements,
        "yfinance_errors": yf_errors,
        "price_history_errors": price_history_errors,
        "cache": cache_stats,
        "registry": registry.to_public_dict(),
    }


def write_data_feeder_snapshot(
    snapshot: dict[str, Any],
    *,
    path: Path = DATA_FEEDER_LATEST_PATH,
    public_path: Path = DATA_FEEDER_PUBLIC_PATH,
) -> None:
    atomic_write_json(path, snapshot, indent=2)
    atomic_write_json(public_path, snapshot, indent=2)
