"""Leakage-safe supervised ranker for forward alpha forecasts.

The ranker is deliberately offline. It can suggest expected returns for the
portfolio optimizer, but it never sizes or executes trades.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from invest.config import DATA_DIR
from invest.io import atomic_write_json, atomic_write_text

VERSION = "2026-07-supervised-ranker-v1"
SUPERVISED_RANKER_PATH = DATA_DIR / "learning" / "supervised_ranker.json"
TRAINING_ROWS_PATH = DATA_DIR / "learning" / "supervised_ranker_training_rows.jsonl"
YFINANCE_PRICE_CACHE_PATH = DATA_DIR / "learning" / "yfinance_adjusted_close_cache.json"
DEFAULT_HORIZONS = (21, 63, 126)
HORIZON_WEIGHTS = {21: 0.25, 63: 0.35, 126: 0.40}
DEFAULT_MIN_TRAINING_ROWS = 60
DEFAULT_MIN_FEATURE_COVERAGE = 0.08
DEFAULT_MAX_TRAINING_ROWS_OUTPUT = 5000
DEFAULT_FALLBACK_BENCHMARKS = ("QQQ",)
IDENTIFIER_COLUMNS = {
    "Ticker",
    "ticker",
    "symbol",
    "Symbol",
    "Name",
    "name",
    "Company",
    "company",
    "Sector",
    "sector",
    "Industry",
    "industry",
}
LEAKY_PREFIXES = (
    "Return_",
    "Returns_",
    "Forward_",
    "Future_",
)
LEAKY_COLUMNS = {
    "forward_return_pct",
    "forward_alpha_pct",
    "label",
    "target",
}


@dataclass(frozen=True)
class QuantSnapshot:
    path: Path
    as_of: date
    built_at: datetime
    rows: list[dict[str, Any]]


@dataclass(frozen=True)
class PriceSnapshot:
    path: Path
    as_of: date
    built_at: datetime
    prices: dict[str, float]


def load_supervised_ranker_artifact(path: Path | None = None) -> dict[str, Any] | None:
    """Load the latest supervised-ranker artifact if it exists."""
    artifact_path = path or SUPERVISED_RANKER_PATH
    if not artifact_path.exists():
        return None
    try:
        payload = json.loads(artifact_path.read_text())
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def build_and_write_supervised_ranker(
    *,
    quant_dir: Path | None = None,
    price_dir: Path | None = None,
    output_path: Path | None = None,
    training_rows_path: Path | None = None,
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    benchmark_symbol: str = "SPY",
    fallback_benchmark_symbols: tuple[str, ...] = DEFAULT_FALLBACK_BENCHMARKS,
    min_training_rows: int = DEFAULT_MIN_TRAINING_ROWS,
    min_feature_coverage: float = DEFAULT_MIN_FEATURE_COVERAGE,
    max_training_rows_output: int | None = DEFAULT_MAX_TRAINING_ROWS_OUTPUT,
    use_yfinance_backfill: bool = True,
    yfinance_cache_path: Path | None = None,
    yfinance_refresh: bool = False,
) -> dict[str, Any]:
    """Build the supervised ranker and persist the model artifact plus rows."""
    output = output_path or SUPERVISED_RANKER_PATH
    rows_output = training_rows_path or TRAINING_ROWS_PATH
    artifact, training_rows = build_supervised_ranker(
        quant_dir=quant_dir or DATA_DIR / "artifacts" / "quant",
        price_dir=price_dir or DATA_DIR / "artifacts" / "prices",
        horizons=horizons,
        benchmark_symbol=benchmark_symbol,
        fallback_benchmark_symbols=fallback_benchmark_symbols,
        min_training_rows=min_training_rows,
        min_feature_coverage=min_feature_coverage,
        use_yfinance_backfill=use_yfinance_backfill,
        yfinance_cache_path=yfinance_cache_path or YFINANCE_PRICE_CACHE_PATH,
        yfinance_refresh=yfinance_refresh,
    )
    artifact["artifact_path"] = str(output)
    artifact["training_rows_path"] = str(rows_output)
    artifact["training_rows_written"] = (
        min(len(training_rows), max_training_rows_output)
        if max_training_rows_output is not None
        else len(training_rows)
    )
    artifact["training_rows_output_is_sample"] = (
        max_training_rows_output is not None and len(training_rows) > max_training_rows_output
    )
    atomic_write_json(output, artifact, indent=2)
    persisted_rows = training_rows if max_training_rows_output is None else training_rows[:max_training_rows_output]
    rows_text = "\n".join(json.dumps(row, sort_keys=True, allow_nan=False) for row in persisted_rows)
    atomic_write_text(rows_output, rows_text + ("\n" if rows_text else ""))
    return artifact


def build_supervised_ranker(
    *,
    quant_dir: Path,
    price_dir: Path,
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    benchmark_symbol: str = "SPY",
    fallback_benchmark_symbols: tuple[str, ...] = DEFAULT_FALLBACK_BENCHMARKS,
    min_training_rows: int = DEFAULT_MIN_TRAINING_ROWS,
    min_feature_coverage: float = DEFAULT_MIN_FEATURE_COVERAGE,
    use_yfinance_backfill: bool = True,
    yfinance_cache_path: Path | None = None,
    yfinance_refresh: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build a LightGBM/XGBoost-style supervised ranker from lane artifacts.

    Labels are calculated only from future price artifacts. Same-snapshot
    trailing return fields such as ``Return_21d`` are excluded from features
    and are never used as labels.
    """
    quant_snapshots = load_quant_snapshots(quant_dir)
    local_price_snapshots = load_price_snapshots(price_dir)
    yfinance_snapshots: list[PriceSnapshot] = []
    yfinance_status: dict[str, Any] = {"enabled": bool(use_yfinance_backfill), "status": "disabled"}
    benchmark_symbols = _benchmark_symbols(benchmark_symbol, fallback_benchmark_symbols)
    if use_yfinance_backfill:
        yfinance_snapshots, yfinance_status = load_or_fetch_yfinance_price_snapshots(
            quant_snapshots=quant_snapshots,
            horizons=horizons,
            benchmark_symbols=benchmark_symbols,
            cache_path=yfinance_cache_path or YFINANCE_PRICE_CACHE_PATH,
            refresh=yfinance_refresh,
        )
    price_snapshots = _merge_price_snapshots(local_price_snapshots, yfinance_snapshots)
    training_rows = build_training_rows(
        quant_snapshots=quant_snapshots,
        price_snapshots=price_snapshots,
        horizons=horizons,
        benchmark_symbols=benchmark_symbols,
    )
    label_readiness = _label_readiness(
        quant_snapshots=quant_snapshots,
        price_snapshots=price_snapshots,
        horizons=horizons,
    )
    feature_columns, dropped_columns, feature_missingness, symbol_missingness = _select_feature_columns(
        training_rows,
        min_feature_coverage=min_feature_coverage,
    )
    latest_snapshot = quant_snapshots[-1] if quant_snapshots else None
    latest_prediction_rows = _latest_feature_rows(latest_snapshot) if latest_snapshot else []
    models: dict[str, Any] = {}
    predictions_by_symbol: dict[str, dict[str, Any]] = {}
    trained_horizons: list[int] = []

    for horizon in horizons:
        model_info, horizon_predictions = _fit_horizon_model(
            training_rows=training_rows,
            latest_rows=latest_prediction_rows,
            feature_columns=feature_columns,
            horizon=horizon,
            min_training_rows=min_training_rows,
        )
        models[str(horizon)] = model_info
        if model_info.get("status") == "trained":
            trained_horizons.append(horizon)
        for prediction in horizon_predictions:
            symbol = prediction["symbol"]
            row = predictions_by_symbol.setdefault(
                symbol,
                {
                    "symbol": symbol,
                    "as_of": latest_snapshot.as_of.isoformat() if latest_snapshot else None,
                    "available_horizons": [],
                    "model_family": "supervised_ranker",
                    "allowed_use": "optimizer_input_forecast",
                    "direct_position_sizing": False,
                    "live_execution": False,
                },
            )
            key = f"learned_expected_return_pct_{horizon}d"
            row[key] = prediction["expected_return_pct"]
            row["available_horizons"].append(horizon)
            row.setdefault("horizon_confidence", {})[str(horizon)] = prediction["confidence"]

    predictions = _finalize_predictions(predictions_by_symbol, trained_horizons)
    status = "trained" if trained_horizons else "insufficient_labels" if training_rows else "no_feature_rows"
    labeled_counts = {
        str(horizon): sum(1 for row in training_rows if str(horizon) in row.get("labels", {}))
        for horizon in horizons
    }
    artifact = {
        "version": VERSION,
        "built_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "status": status,
        "mode": "offline_supervised_ranker",
        "objective": "predict_forward_21d_63d_126d_alpha_for_rank_ordering",
        "live_execution": False,
        "safety_layer": {
            "optimizer_remains_authoritative": True,
            "ranker_output": "expected_return_or_rank_score_only",
            "direct_position_sizing": False,
            "later_bandit_or_rl_allowed_outputs": ["action_score", "expected_return_delta_pct"],
            "off_policy_evaluation_required_before_trust": True,
            "enforced_by_optimizer": [
                "max_weight",
                "vol_target",
                "sector_bucket_limits",
                "factor_limits",
                "turnover",
                "no_live_execution",
            ],
        },
        "roadmap": {
            "current": "supervised_ranker_baseline",
            "next": "contextual_bandit_from_paper_trades_and_decision_ledger",
            "later": "offline_rl_cql_iql_bcq_after_enough_outcomes",
            "off_policy_evaluation": "required_before_trusting_bandit_or_rl_policy",
            "offline_rl_algorithms_allowed_later": ["CQL", "IQL", "BCQ"],
            "offline_rl_requires_realized_outcomes_not_feature_rows": True,
            "live_exploration": False,
        },
        "horizons": list(horizons),
        "benchmark_symbol": benchmark_symbol.upper(),
        "fallback_benchmark_symbols": [symbol for symbol in benchmark_symbols if symbol != benchmark_symbol.upper()],
        "label_policy": {
            "target": "forward_alpha_pct",
            "source": "future price lane artifacts plus yfinance adjusted-close cache when local artifacts are insufficient",
            "same_snapshot_trailing_returns_used_as_labels": False,
            "business_day_horizons": True,
        },
        "training": {
            "quant_snapshot_count": len(quant_snapshots),
            "local_price_snapshot_count": len(local_price_snapshots),
            "yfinance_price_snapshot_count": len(yfinance_snapshots),
            "price_snapshot_count": len(price_snapshots),
            "feature_rows": len(training_rows),
            "labeled_rows_by_horizon": labeled_counts,
            "min_training_rows": min_training_rows,
            "trained_horizons": trained_horizons,
            "latest_feature_as_of": latest_snapshot.as_of.isoformat() if latest_snapshot else None,
        },
        "label_readiness": label_readiness,
        "yfinance_backfill": yfinance_status,
        "feature_columns": feature_columns,
        "dropped_feature_columns": dropped_columns,
        "missingness": {
            "feature_missingness": feature_missingness[:40],
            "symbols_with_most_missing_features": symbol_missingness[:40],
        },
        "models": models,
        "predictions": predictions,
    }
    return artifact, training_rows


def load_quant_snapshots(quant_dir: Path) -> list[QuantSnapshot]:
    rows: list[QuantSnapshot] = []
    for path in sorted(Path(quant_dir).glob("*.json")):
        if path.stem == "latest":
            continue
        payload = _load_json(path)
        quant = _quant_payload(payload)
        rankings = quant.get("rankings") if isinstance(quant, dict) else None
        if not isinstance(rankings, list) or not rankings:
            continue
        as_of, built_at = _artifact_clock(payload, path, nested=quant)
        rows.append(
            QuantSnapshot(
                path=path,
                as_of=as_of,
                built_at=built_at,
                rows=[row for row in rankings if isinstance(row, dict)],
            )
        )
    rows.sort(key=lambda snap: (snap.as_of, snap.built_at, snap.path.name))
    return rows


def load_price_snapshots(price_dir: Path) -> list[PriceSnapshot]:
    rows: list[PriceSnapshot] = []
    for path in sorted(Path(price_dir).glob("*.json")):
        if path.stem == "latest":
            continue
        payload = _load_json(path)
        prices = _extract_price_map(payload)
        if not prices:
            continue
        as_of, built_at = _artifact_clock(payload, path, nested=None)
        rows.append(PriceSnapshot(path=path, as_of=as_of, built_at=built_at, prices=prices))
    rows.sort(key=lambda snap: (snap.as_of, snap.built_at, snap.path.name))
    return rows


def load_or_fetch_yfinance_price_snapshots(
    *,
    quant_snapshots: list[QuantSnapshot],
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    benchmark_symbols: tuple[str, ...] = ("SPY", "QQQ"),
    cache_path: Path = YFINANCE_PRICE_CACHE_PATH,
    refresh: bool = False,
) -> tuple[list[PriceSnapshot], dict[str, Any]]:
    symbols = sorted(
        {
            symbol
            for snapshot in quant_snapshots
            for row in snapshot.rows
            if (symbol := _symbol(row))
        }
        | {symbol.upper() for symbol in benchmark_symbols if symbol}
    )
    if not quant_snapshots or not symbols:
        return [], {"enabled": True, "status": "no_symbols", "snapshot_count": 0, "symbol_count": 0}

    start_date = min(snapshot.as_of for snapshot in quant_snapshots) - timedelta(days=7)
    target_end = _add_business_days(max(snapshot.as_of for snapshot in quant_snapshots), max(horizons or (0,)))
    end_date = target_end + timedelta(days=10)
    cached = None if refresh else _load_yfinance_cache(cache_path)
    if cached and _cache_covers(cached, symbols=symbols, start_date=start_date, end_date=end_date):
        snapshots = _snapshots_from_yfinance_cache(cached, cache_path)
        return snapshots, {
            "enabled": True,
            "status": "cache_hit",
            "cache_path": str(cache_path),
            "symbol_count": len(symbols),
            "snapshot_count": len(snapshots),
            "start_date": start_date.isoformat(),
            "actual_end_date": max((snapshot.as_of for snapshot in snapshots), default=None).isoformat() if snapshots else None,
            "requested_end_date": end_date.isoformat(),
        }

    try:
        snapshots = _fetch_yfinance_adjusted_close_snapshots(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            cache_path=cache_path,
        )
    except Exception as exc:
        stale = _snapshots_from_yfinance_cache(cached, cache_path) if cached else []
        return stale, {
            "enabled": True,
            "status": "fetch_failed_using_stale_cache" if stale else "fetch_failed",
            "reason": str(exc),
            "cache_path": str(cache_path),
            "symbol_count": len(symbols),
            "snapshot_count": len(stale),
            "start_date": start_date.isoformat(),
            "actual_end_date": max((snapshot.as_of for snapshot in stale), default=None).isoformat() if stale else None,
            "requested_end_date": end_date.isoformat(),
        }
    return snapshots, {
        "enabled": True,
        "status": "fetched",
        "cache_path": str(cache_path),
        "symbol_count": len(symbols),
        "snapshot_count": len(snapshots),
        "start_date": start_date.isoformat(),
        "actual_end_date": max((snapshot.as_of for snapshot in snapshots), default=None).isoformat() if snapshots else None,
        "requested_end_date": end_date.isoformat(),
    }


def build_training_rows(
    *,
    quant_snapshots: list[QuantSnapshot],
    price_snapshots: list[PriceSnapshot],
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    benchmark_symbols: tuple[str, ...] = ("SPY", "QQQ"),
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    benchmarks = tuple(symbol.upper() for symbol in benchmark_symbols if symbol)
    for snapshot in quant_snapshots:
        start_prices = _price_snapshot_for_start(price_snapshots, snapshot.as_of)
        for raw_row in snapshot.rows:
            symbol = _symbol(raw_row)
            if not symbol:
                continue
            features = extract_feature_vector(raw_row)
            if not features:
                continue
            labels = _labels_for_symbol(
                symbol=symbol,
                as_of=snapshot.as_of,
                start_prices=start_prices,
                price_snapshots=price_snapshots,
                horizons=horizons,
                benchmark_symbols=benchmarks,
            )
            rows.append(
                {
                    "symbol": symbol,
                    "feature_as_of": snapshot.as_of.isoformat(),
                    "features": features,
                    "labels": labels,
                    "source": {
                        "quant_artifact": snapshot.path.name,
                        "start_price_artifact": start_prices.path.name if start_prices else None,
                    },
                }
            )
    return rows


def extract_feature_vector(row: dict[str, Any]) -> dict[str, float]:
    features: dict[str, float] = {}
    for key, value in row.items():
        if _is_excluded_feature(str(key)):
            continue
        numeric = _as_float(value)
        if numeric is None:
            continue
        features[_feature_name(str(key))] = numeric
    sector = str(row.get("Sector") or row.get("sector") or "").strip()
    if sector:
        features[f"Sector={sector}"] = 1.0
    return features


def _fit_horizon_model(
    *,
    training_rows: list[dict[str, Any]],
    latest_rows: list[dict[str, Any]],
    feature_columns: list[str],
    horizon: int,
    min_training_rows: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    labeled = [row for row in training_rows if str(horizon) in row.get("labels", {})]
    if len(labeled) < min_training_rows:
        return (
            {
                "status": "insufficient_labels",
                "train_rows": len(labeled),
                "min_training_rows": min_training_rows,
                "algorithm": None,
            },
            [],
        )
    labeled.sort(key=lambda row: (row.get("feature_as_of") or "", row.get("symbol") or ""))
    y = np.array([float(row["labels"][str(horizon)]["forward_alpha_pct"]) for row in labeled], dtype=float)
    x = _matrix(labeled, feature_columns)
    validation_count = max(1, min(len(labeled) // 5, 250)) if len(labeled) >= 10 else 0
    if validation_count:
        x_train, y_train = x[:-validation_count], y[:-validation_count]
        x_valid, y_valid = x[-validation_count:], y[-validation_count:]
    else:
        x_train, y_train = x, y
        x_valid, y_valid = np.empty((0, len(feature_columns))), np.array([], dtype=float)

    model, algorithm = _new_regressor(random_state=17 + horizon)
    try:
        model.fit(x_train, y_train)
    except Exception as exc:
        return (
            {
                "status": "fit_failed",
                "train_rows": len(labeled),
                "algorithm": algorithm,
                "reason": str(exc),
            },
            [],
        )

    validation: dict[str, Any] = {"rows": int(len(y_valid))}
    if len(y_valid):
        valid_pred = np.asarray(model.predict(x_valid), dtype=float)
        validation = {
            "rows": int(len(y_valid)),
            "mae_pct": round(float(np.mean(np.abs(valid_pred - y_valid))), 4),
            "rank_ic": _rounded(_rank_correlation(valid_pred, y_valid), 4),
        }
    confidence = _model_confidence(train_rows=len(labeled), min_training_rows=min_training_rows, validation=validation)
    predictions: list[dict[str, Any]] = []
    if latest_rows:
        latest_x = _matrix(latest_rows, feature_columns)
        latest_pred = np.asarray(model.predict(latest_x), dtype=float)
        for row, expected in zip(latest_rows, latest_pred):
            if not math.isfinite(float(expected)):
                continue
            predictions.append(
                {
                    "symbol": row["symbol"],
                    "expected_return_pct": round(float(expected), 4),
                    "confidence": confidence,
                }
            )
    return (
        {
            "status": "trained",
            "algorithm": algorithm,
            "train_rows": int(len(x_train)),
            "validation": validation,
            "feature_count": len(feature_columns),
            "confidence": confidence,
            "target": f"forward_{horizon}d_alpha_pct",
        },
        predictions,
    )


def _new_regressor(*, random_state: int) -> tuple[Any, str]:
    try:
        from lightgbm import LGBMRegressor  # type: ignore

        return (
            LGBMRegressor(
                n_estimators=240,
                learning_rate=0.04,
                num_leaves=31,
                subsample=0.85,
                colsample_bytree=0.85,
                random_state=random_state,
                verbose=-1,
            ),
            "lightgbm",
        )
    except Exception:
        pass
    try:
        from xgboost import XGBRegressor  # type: ignore

        return (
            XGBRegressor(
                n_estimators=260,
                learning_rate=0.04,
                max_depth=4,
                subsample=0.85,
                colsample_bytree=0.85,
                objective="reg:squarederror",
                random_state=random_state,
            ),
            "xgboost",
        )
    except Exception:
        pass
    from sklearn.ensemble import HistGradientBoostingRegressor

    return (
        HistGradientBoostingRegressor(
            max_iter=220,
            learning_rate=0.05,
            l2_regularization=0.05,
            min_samples_leaf=1,
            random_state=random_state,
        ),
        "sklearn_hist_gradient_boosting",
    )


def _select_feature_columns(
    rows: list[dict[str, Any]],
    *,
    min_feature_coverage: float,
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    counts: dict[str, int] = {}
    symbol_totals: dict[str, int] = {}
    symbol_missing: dict[str, int] = {}
    for row in rows:
        features = row.get("features") or {}
        for feature in features:
            counts[feature] = counts.get(feature, 0) + 1
    total = max(1, len(rows))
    kept = sorted(feature for feature, count in counts.items() if count / total >= min_feature_coverage)
    kept_set = set(kept)
    for row in rows:
        symbol = str(row.get("symbol") or "").upper()
        if not symbol:
            continue
        feature_keys = set((row.get("features") or {}).keys())
        symbol_totals[symbol] = symbol_totals.get(symbol, 0) + len(kept)
        symbol_missing[symbol] = symbol_missing.get(symbol, 0) + len(kept_set - feature_keys)
    dropped = [
        {
            "feature": feature,
            "coverage_pct": round(count / total * 100.0, 2),
            "available_rows": count,
        }
        for feature, count in sorted(counts.items(), key=lambda item: (item[1], item[0]))
        if feature not in kept_set
    ]
    feature_missingness = [
        {
            "feature": feature,
            "missing_pct": round((1.0 - counts.get(feature, 0) / total) * 100.0, 2),
            "available_rows": counts.get(feature, 0),
        }
        for feature in sorted(kept, key=lambda name: (counts.get(name, 0), name))
    ]
    symbol_report = [
        {
            "symbol": symbol,
            "missing_feature_count": missing,
            "missing_pct": round(missing / max(1, symbol_totals.get(symbol, 0)) * 100.0, 2),
        }
        for symbol, missing in symbol_missing.items()
    ]
    symbol_report.sort(key=lambda row: (row["missing_feature_count"], row["symbol"]), reverse=True)
    return kept, dropped[:80], feature_missingness, symbol_report


def _latest_feature_rows(snapshot: QuantSnapshot | None) -> list[dict[str, Any]]:
    if snapshot is None:
        return []
    rows: list[dict[str, Any]] = []
    for raw_row in snapshot.rows:
        symbol = _symbol(raw_row)
        features = extract_feature_vector(raw_row)
        if symbol and features:
            rows.append(
                {
                    "symbol": symbol,
                    "feature_as_of": snapshot.as_of.isoformat(),
                    "features": features,
                    "labels": {},
                    "source": {"quant_artifact": snapshot.path.name},
                }
            )
    return rows


def _finalize_predictions(
    predictions_by_symbol: dict[str, dict[str, Any]],
    trained_horizons: list[int],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in predictions_by_symbol.values():
        horizons = sorted(set(int(h) for h in row.get("available_horizons") or []))
        weighted = 0.0
        total_weight = 0.0
        confidence_values: list[float] = []
        for horizon in horizons:
            key = f"learned_expected_return_pct_{horizon}d"
            value = _as_float(row.get(key))
            if value is None:
                continue
            weight = HORIZON_WEIGHTS.get(horizon, 1.0)
            weighted += value * weight
            total_weight += weight
            horizon_confidence = _as_float((row.get("horizon_confidence") or {}).get(str(horizon)))
            if horizon_confidence is not None:
                confidence_values.append(horizon_confidence)
        if total_weight <= 0:
            continue
        expected = weighted / total_weight
        confidence = sum(confidence_values) / len(confidence_values) if confidence_values else 0.25
        row["learned_expected_return_pct"] = round(expected, 4)
        row["learned_rank_score"] = round(_clip(50.0 + expected * 2.0, 0.0, 100.0), 4)
        row["model_confidence"] = round(_clip(confidence, 0.05, 0.65), 4)
        row["available_horizons"] = horizons
        row["trained_horizons"] = trained_horizons
        rows.append(row)
    rows.sort(key=lambda item: float(item.get("learned_expected_return_pct") or -999), reverse=True)
    return rows


def _fetch_yfinance_adjusted_close_snapshots(
    *,
    symbols: list[str],
    start_date: date,
    end_date: date,
    cache_path: Path,
) -> list[PriceSnapshot]:
    import pandas as pd
    import yfinance as yf

    raw = yf.download(
        tickers=symbols,
        start=start_date.isoformat(),
        end=(end_date + timedelta(days=1)).isoformat(),
        auto_adjust=True,
        progress=False,
        threads=True,
        group_by="column",
    )
    if raw is None or raw.empty:
        raise RuntimeError("yfinance returned no adjusted close data")
    if isinstance(raw.columns, pd.MultiIndex):
        if "Close" in raw.columns.get_level_values(0):
            close = raw["Close"]
        elif "Adj Close" in raw.columns.get_level_values(0):
            close = raw["Adj Close"]
        else:
            raise RuntimeError(f"yfinance response missing Close/Adj Close columns: {list(raw.columns)[:8]}")
    else:
        close = raw[["Close"]] if "Close" in raw.columns else raw[["Adj Close"]]
        close.columns = [symbols[0]]
    close = close.dropna(how="all")
    if close.empty:
        raise RuntimeError("yfinance close matrix is empty after dropping all-null rows")

    rows = []
    for index, values in close.iterrows():
        as_of = index.date() if hasattr(index, "date") else date.fromisoformat(str(index)[:10])
        prices = {
            str(symbol).upper(): round(float(value), 6)
            for symbol, value in values.items()
            if _as_float(value) is not None and float(value) > 0
        }
        if prices:
            rows.append({"as_of": as_of.isoformat(), "prices": prices})
    actual_start = rows[0]["as_of"] if rows else start_date.isoformat()
    actual_end = rows[-1]["as_of"] if rows else start_date.isoformat()
    payload = {
        "version": "2026-07-yfinance-adjusted-close-cache-v1",
        "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "start_date": actual_start,
        "end_date": actual_end,
        "requested_start_date": start_date.isoformat(),
        "requested_end_date": end_date.isoformat(),
        "symbols": symbols,
        "rows": rows,
    }
    atomic_write_json(cache_path, payload, indent=2)
    return _snapshots_from_yfinance_cache(payload, cache_path)


def _load_yfinance_cache(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text())
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _cache_covers(
    payload: dict[str, Any],
    *,
    symbols: list[str],
    start_date: date,
    end_date: date,
) -> bool:
    cached_symbols = {str(symbol).upper() for symbol in payload.get("symbols") or []}
    if not set(symbols).issubset(cached_symbols):
        return False
    cached_start = _parse_date(payload.get("start_date"))
    cached_end = _parse_date(payload.get("end_date"))
    required_end = min(end_date, date.today())
    return bool(cached_start and cached_end and cached_start <= start_date and cached_end >= required_end)


def _snapshots_from_yfinance_cache(payload: dict[str, Any] | None, path: Path) -> list[PriceSnapshot]:
    if not isinstance(payload, dict):
        return []
    built_at = _parse_datetime(payload.get("fetched_at")) or datetime.now(timezone.utc)
    snapshots: list[PriceSnapshot] = []
    for row in payload.get("rows") or []:
        if not isinstance(row, dict):
            continue
        as_of = _parse_date(row.get("as_of"))
        prices = {
            str(symbol).upper(): float(price)
            for symbol, price in (row.get("prices") or {}).items()
            if _as_float(price) is not None and float(price) > 0
        }
        if as_of and prices:
            snapshots.append(PriceSnapshot(path=path, as_of=as_of, built_at=built_at, prices=prices))
    snapshots.sort(key=lambda snap: (snap.as_of, snap.built_at, snap.path.name))
    return snapshots


def _merge_price_snapshots(
    local_snapshots: list[PriceSnapshot],
    backfill_snapshots: list[PriceSnapshot],
) -> list[PriceSnapshot]:
    by_day: dict[date, PriceSnapshot] = {}
    for snapshot in backfill_snapshots:
        by_day[snapshot.as_of] = snapshot
    for snapshot in local_snapshots:
        prior = by_day.get(snapshot.as_of)
        prices = dict((prior.prices if prior else {}) or {})
        prices.update(snapshot.prices)
        by_day[snapshot.as_of] = PriceSnapshot(
            path=snapshot.path,
            as_of=snapshot.as_of,
            built_at=snapshot.built_at,
            prices=prices,
        )
    return sorted(by_day.values(), key=lambda snap: (snap.as_of, snap.built_at, snap.path.name))


def _benchmark_symbols(primary: str, fallbacks: tuple[str, ...]) -> tuple[str, ...]:
    out: list[str] = []
    for symbol in (primary, *fallbacks):
        normalized = str(symbol or "").upper().strip()
        if normalized and normalized not in out:
            out.append(normalized)
    return tuple(out)


def _label_readiness(
    *,
    quant_snapshots: list[QuantSnapshot],
    price_snapshots: list[PriceSnapshot],
    horizons: tuple[int, ...],
) -> dict[str, Any]:
    latest_price_date = max((snapshot.as_of for snapshot in price_snapshots), default=None)
    earliest_feature_date = min((snapshot.as_of for snapshot in quant_snapshots), default=None)
    rows: dict[str, Any] = {}
    for horizon in horizons:
        first_target = _add_business_days(earliest_feature_date, horizon) if earliest_feature_date else None
        eligible_snapshots = (
            sum(1 for snapshot in quant_snapshots if latest_price_date and _add_business_days(snapshot.as_of, horizon) <= latest_price_date)
            if latest_price_date
            else 0
        )
        if not latest_price_date or not first_target:
            status = "missing_price_history"
        elif latest_price_date < first_target:
            status = "waiting_for_future_prices"
        elif eligible_snapshots > 0:
            status = "date_window_ready_check_symbol_coverage"
        else:
            status = "insufficient_date_window"
        rows[str(horizon)] = {
            "status": status,
            "earliest_feature_date": earliest_feature_date.isoformat() if earliest_feature_date else None,
            "first_possible_label_date": first_target.isoformat() if first_target else None,
            "latest_price_date": latest_price_date.isoformat() if latest_price_date else None,
            "eligible_snapshot_count_by_date": eligible_snapshots,
        }
    return rows


def _labels_for_symbol(
    *,
    symbol: str,
    as_of: date,
    start_prices: PriceSnapshot | None,
    price_snapshots: list[PriceSnapshot],
    horizons: tuple[int, ...],
    benchmark_symbols: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    if start_prices is None:
        return {}
    start_price = start_prices.prices.get(symbol)
    if start_price is None or start_price <= 0:
        return {}
    start_benchmarks = {
        benchmark: start_prices.prices.get(benchmark)
        for benchmark in benchmark_symbols
        if start_prices.prices.get(benchmark) is not None
    }
    labels: dict[str, dict[str, Any]] = {}
    for horizon in horizons:
        target_date = _add_business_days(as_of, horizon)
        end_snapshot = _first_price_snapshot_on_or_after(price_snapshots, target_date)
        if end_snapshot is None:
            continue
        end_price = end_snapshot.prices.get(symbol)
        if end_price is None or end_price <= 0:
            continue
        forward_return = (end_price / start_price - 1.0) * 100.0
        benchmark_symbol = next(
            (
                benchmark
                for benchmark, start_benchmark in start_benchmarks.items()
                if start_benchmark is not None
                and start_benchmark > 0
                and end_snapshot.prices.get(benchmark) is not None
                and end_snapshot.prices.get(benchmark) > 0
            ),
            None,
        )
        start_benchmark = start_benchmarks.get(benchmark_symbol) if benchmark_symbol else None
        end_benchmark = end_snapshot.prices.get(benchmark_symbol) if benchmark_symbol else None
        if benchmark_symbol and start_benchmark is not None and start_benchmark > 0 and end_benchmark is not None and end_benchmark > 0:
            benchmark_return = (end_benchmark / start_benchmark - 1.0) * 100.0
            forward_alpha = forward_return - benchmark_return
            basis = "benchmark_relative"
        else:
            benchmark_return = None
            forward_alpha = forward_return
            basis = "absolute_return_missing_benchmark"
        labels[str(horizon)] = {
            "forward_return_pct": round(forward_return, 4),
            "benchmark_return_pct": round(benchmark_return, 4) if benchmark_return is not None else None,
            "benchmark_symbol": benchmark_symbol,
            "forward_alpha_pct": round(forward_alpha, 4),
            "basis": basis,
            "target_business_days": horizon,
            "observed_on": end_snapshot.as_of.isoformat(),
            "end_price_artifact": end_snapshot.path.name,
        }
    return labels


def _price_snapshot_for_start(snapshots: list[PriceSnapshot], as_of: date) -> PriceSnapshot | None:
    prior = [snapshot for snapshot in snapshots if snapshot.as_of <= as_of]
    if prior:
        return prior[-1]
    future = [snapshot for snapshot in snapshots if snapshot.as_of >= as_of]
    return future[0] if future else None


def _first_price_snapshot_on_or_after(snapshots: list[PriceSnapshot], as_of: date) -> PriceSnapshot | None:
    for snapshot in snapshots:
        if snapshot.as_of >= as_of:
            return snapshot
    return None


def _matrix(rows: list[dict[str, Any]], feature_columns: list[str]) -> np.ndarray:
    matrix = np.empty((len(rows), len(feature_columns)), dtype=float)
    matrix.fill(np.nan)
    for i, row in enumerate(rows):
        features = row.get("features") or {}
        for j, feature in enumerate(feature_columns):
            value = _as_float(features.get(feature))
            if value is not None:
                matrix[i, j] = value
    return matrix


def _extract_price_map(payload: Any) -> dict[str, float]:
    prices: dict[str, float] = {}
    for obj in _walk_objects(payload):
        symbol = _symbol(obj)
        if not symbol:
            continue
        price = None
        for key in ("last_price", "price", "close", "Close", "regularMarketPrice", "currentPrice"):
            price = _as_float(obj.get(key))
            if price is not None and price > 0:
                break
        if price is not None and price > 0:
            prices[symbol] = price
    return prices


def _walk_objects(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_objects(child)


def _artifact_clock(payload: dict[str, Any], path: Path, *, nested: dict[str, Any] | None) -> tuple[date, datetime]:
    built_at = _parse_datetime(payload.get("built_at")) or _datetime_from_stem(path) or datetime.now(timezone.utc)
    raw_as_of = payload.get("as_of") or (nested or {}).get("as_of") or (nested or {}).get("built_on")
    as_of = _parse_date(raw_as_of) or built_at.date()
    return as_of, built_at


def _quant_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if isinstance(payload.get("payload"), dict) and isinstance(payload["payload"].get("quant"), dict):
        return payload["payload"]["quant"]
    if isinstance(payload.get("quant"), dict):
        return payload["quant"]
    if isinstance(payload.get("rankings"), list):
        return payload
    return {}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text())
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _datetime_from_stem(path: Path) -> datetime | None:
    try:
        return datetime.strptime(path.stem, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _symbol(row: dict[str, Any]) -> str:
    raw = row.get("symbol") or row.get("Symbol") or row.get("Ticker") or row.get("ticker")
    return str(raw or "").strip().upper()


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _is_excluded_feature(key: str) -> bool:
    if key in IDENTIFIER_COLUMNS or key in LEAKY_COLUMNS:
        return True
    lowered = key.lower()
    if lowered in LEAKY_COLUMNS:
        return True
    return any(key.startswith(prefix) for prefix in LEAKY_PREFIXES)


def _feature_name(key: str) -> str:
    return key.strip().replace(" ", "_").replace("/", "_to_")


def _add_business_days(start: date, days: int) -> date:
    current = start
    remaining = days
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def _rank_correlation(predicted: np.ndarray, realized: np.ndarray) -> float | None:
    if len(predicted) < 2 or len(realized) < 2:
        return None
    pred_rank = _rankdata(predicted)
    real_rank = _rankdata(realized)
    if np.std(pred_rank) <= 0 or np.std(real_rank) <= 0:
        return None
    corr = float(np.corrcoef(pred_rank, real_rank)[0, 1])
    return corr if math.isfinite(corr) else None


def _rankdata(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    ranks[order] = np.arange(1, len(values) + 1, dtype=float)
    return ranks


def _model_confidence(*, train_rows: int, min_training_rows: int, validation: dict[str, Any]) -> float:
    sample_score = min(0.30, math.log10(max(train_rows, 1) / max(min_training_rows, 1) + 1.0) * 0.45)
    rank_ic = _as_float(validation.get("rank_ic"))
    validation_score = 0.0 if rank_ic is None else _clip(rank_ic, -0.2, 0.4) * 0.5
    return round(_clip(0.20 + sample_score + validation_score, 0.10, 0.65), 4)


def _rounded(value: float | None, digits: int) -> float | None:
    return round(value, digits) if value is not None else None


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
