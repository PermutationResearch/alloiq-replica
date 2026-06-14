from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from statistics import mean, pstdev
from typing import Any

from invest.config import DATA_DIR, bucket_for
from invest.engine.consensus import SymbolConsensus
from invest.engine.research_alpha import AI_THESIS_BUCKETS

try:
    import numpy as np
except Exception:  # pragma: no cover - numpy is available in the normal pipeline.
    np = None


FACTOR_TAXONOMY: list[dict[str, Any]] = [
    {
        "key": "MKTBETA",
        "label": "Market Beta",
        "group": "style",
        "status": "proxy",
        "definition": "Active beta versus SPY. Positive exposure means the book behaves more levered to broad equity.",
        "why_it_matters": "Keeps portfolio gains from being confused with simply owning more market beta.",
    },
    {
        "key": "MOM11M",
        "label": "Momentum",
        "group": "style",
        "status": "proxy",
        "definition": "Medium-term momentum proxy from the quant momentum score and 63-day return.",
        "why_it_matters": "Flags when alpha is really a momentum rotation.",
    },
    {
        "key": "RESVOL",
        "label": "Residual Volatility",
        "group": "risk",
        "status": "proxy",
        "definition": "Stock-specific blow-up risk proxy from GARCH volatility and local price dispersion.",
        "why_it_matters": "Separates idiosyncratic downside from ordinary factor movement.",
    },
    {
        "key": "SIZE",
        "label": "Size",
        "group": "style",
        "status": "proxy",
        "definition": "Large-cap exposure proxy from manager ownership breadth, portfolio prominence, and mega-cap buckets.",
        "why_it_matters": "Prevents a hidden mega-cap technology bet from masquerading as stock-picking.",
    },
    {
        "key": "HFOWN",
        "label": "Hedge Fund Ownership",
        "group": "crowding",
        "status": "public_13f",
        "definition": "Crowding proxy from tracked 13F manager ownership breadth and peer average weight.",
        "why_it_matters": "Crowded winners can gap down when managers rush for the same exit.",
    },
    {
        "key": "FLOWDPI",
        "label": "Flow DPI",
        "group": "flow",
        "status": "proxy",
        "definition": "FINRA TRF/DPI flow tilt where available; buy-leaning flow is positive and sell-leaning flow is negative.",
        "why_it_matters": "Separates trade pressure from durable company alpha.",
    },
    {
        "key": "AIBETA",
        "label": "AI Beta",
        "group": "theme",
        "status": "thelma",
        "definition": "Theme exposure from AI thesis buckets and company evidence.",
        "why_it_matters": "Makes the core thematic risk budget visible.",
    },
    {
        "key": "QUALITY_VALUE",
        "label": "Quality / Value",
        "group": "style",
        "status": "proxy",
        "definition": "Quant quality-value score, standardized cross-sectionally.",
        "why_it_matters": "Catches cases where apparent alpha is a value or quality factor rebalance.",
    },
    {
        "key": "PASSOWN",
        "label": "Passive Ownership",
        "group": "crowding",
        "status": "issuer_holdings",
        "definition": "Passive/index crowding from current public ETF issuer holdings where covered, backed by institutional ownership, free float, size eligibility, and active-manager residual for gaps.",
        "why_it_matters": "Flags names where ETF/index rebalance flow may matter even when the company thesis is unchanged.",
    },
]

STYLE_FACTORS = ["MKTBETA", "MOM11M", "RESVOL", "SIZE", "HFOWN", "PASSOWN", "FLOWDPI", "AIBETA", "QUALITY_VALUE"]
FACTOR_VOL_ESTIMATES = {
    "MKTBETA": 0.18,
    "MOM11M": 0.10,
    "RESVOL": 0.16,
    "SIZE": 0.08,
    "HFOWN": 0.07,
    "PASSOWN": 0.06,
    "FLOWDPI": 0.06,
    "AIBETA": 0.20,
    "QUALITY_VALUE": 0.08,
}
PROVIDER_SCHEMA_VERSION = "thelma-risk-provider-v1"
PROVIDER_MAX_STALENESS_DAYS = 45
PROVIDER_ALLOWED_NAMES = {"toraniko", "hornli_hsr", "hsr"}
PROVIDER_ALLOWED_HORIZONS = {"5d", "1m", "3m"}


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _source_integrations(
    provider_snapshots: list[dict[str, Any]] | None = None,
    validation_failures: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    provider_snapshots = provider_snapshots or []
    by_provider = {str(row.get("provider") or "").lower(): row for row in provider_snapshots}
    py_ok = sys.version_info >= (3, 10)
    toraniko_snapshot = by_provider.get("toraniko")
    hsr_snapshot = by_provider.get("hornli_hsr") or by_provider.get("hsr")
    etf_snapshot = _etf_issuer_snapshot()
    hsr_default_path = DATA_DIR / "risk_model" / "hornli_hsr" / "latest.json"
    runtime = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    integrations = [
        {
            "key": "toraniko",
            "label": "Toraniko",
            "url": "https://github.com/0xfdf/toraniko",
            "license": "MIT",
            "role": "Local characteristic factor-model engine for market, sector, style returns, residuals, and factor covariance.",
            "status": "active" if toraniko_snapshot else "adapter_ready",
            "contributes_to_model": bool(toraniko_snapshot),
            "inactive_reason": None if toraniko_snapshot else "No Toraniko snapshot joined this run.",
            "current_runtime": runtime,
            "python_requirement": ">=3.10",
            "snapshot_as_of": toraniko_snapshot.get("as_of") if toraniko_snapshot else None,
            "sample_size": toraniko_snapshot.get("sample_size") if toraniko_snapshot else None,
            "blocker": None,
            "capabilities": [
                "style factor scores for value, size, and momentum",
                "market/sector/style factor return estimation",
                "factor covariance suitable for optimization constraints",
                "custom factor math and cleaning utilities",
            ],
            "data_needed": [
                "daily asset returns",
                "market caps",
                "sector membership scores",
                "fundamental descriptors for value factors",
            ],
        },
        {
            "key": "hornli_hsr",
            "label": "Hornli HSR",
            "url": "https://github.com/ajde0606/hornli-hsr",
            "license": "MIT",
            "role": "External open HSR risk-model output provider for descriptors, loadings, factor returns, covariance, specific risk, and specific return.",
            "status": "active" if hsr_snapshot else "configured_inactive",
            "contributes_to_model": bool(hsr_snapshot),
            "inactive_reason": None if hsr_snapshot else f"No Hornli HSR snapshot found at {hsr_default_path}. This adapter is not used in the current regression.",
            "current_runtime": runtime,
            "python_requirement": ">=3.10",
            "snapshot_as_of": hsr_snapshot.get("as_of") if hsr_snapshot else None,
            "sample_size": hsr_snapshot.get("sample_size") if hsr_snapshot else None,
            "blocker": None,
            "capabilities": [
                "descriptors and factor loadings",
                "factor returns",
                "factor covariance",
                "specific risk and specific return",
                "cross-sectional regression and analytics modules",
            ],
            "data_needed": [
                "HSR_PATH pointing at the downloaded Hornli dataset",
                "symbol/date mapping into THELMA holdings",
                "provider freshness and coverage checks",
            ],
        },
        {
            "key": "etf_issuer_holdings",
            "label": "ETF Issuer Holdings",
            "url": "https://www.ssga.com/us/en/intermediary/etfs/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx",
            "license": "Public issuer files",
            "role": "Current SPDR ETF holding files for PASSOWN, passive crowding, and rebalance-flow exposure.",
            "status": "active" if etf_snapshot else "adapter_ready",
            "contributes_to_model": bool(etf_snapshot),
            "inactive_reason": None if etf_snapshot else "No ETF issuer holdings snapshot joined this run.",
            "current_runtime": runtime,
            "python_requirement": ">=3.9",
            "snapshot_as_of": etf_snapshot.get("as_of") if etf_snapshot else None,
            "sample_size": ((etf_snapshot.get("coverage") or {}).get("symbol_count") if etf_snapshot else None),
            "blocker": None,
            "capabilities": [
                "issuer-level ETF shares held by symbol",
                "issuer ownership as shares held divided by shares outstanding",
                "fund-count breadth and rebalance-flow concentration",
                "fallback tagging when a symbol is outside public issuer coverage",
            ],
            "data_needed": [
                "public issuer daily holdings files",
                "shares outstanding from local fundamentals",
                "additional issuers for deeper Vanguard/iShares/Invesco coverage",
            ],
        },
    ]
    if validation_failures:
        integrations.append(
            {
                "key": "provider_validation",
                "label": "Risk Provider Validation",
                "role": "Schema, freshness, coverage, and range checks for external factor snapshots.",
                "status": "validation_failed",
                "contributes_to_model": False,
                "inactive_reason": f"{len(validation_failures)} provider snapshot(s) rejected.",
                "failures": validation_failures,
            }
        )
    return integrations


def _as_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value in (None, ""):
            return default
        out = float(value)
        if math.isnan(out) or math.isinf(out):
            return default
        return out
    except (TypeError, ValueError):
        return default


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _quant_index(quant: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(quant, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in quant.get("rankings") or []:
        sym = str(row.get("Ticker") or row.get("symbol") or "").upper()
        if sym:
            out[sym] = row
    return out


def _flow_index(flow_signal_portfolio: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(flow_signal_portfolio, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in flow_signal_portfolio.get("positions") or []:
        sym = str(row.get("symbol") or "").upper()
        if sym:
            out[sym] = row
    return out


def _target_index(model_targets: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(model_targets, dict):
        return {}
    return {str(row.get("symbol") or "").upper(): row for row in model_targets.get("rows") or [] if row.get("symbol")}


def _zscore(values: dict[str, float]) -> dict[str, float]:
    clean = [v for v in values.values() if v is not None and not math.isnan(v)]
    if len(clean) < 2:
        return {k: 0.0 for k in values}
    mu = mean(clean)
    sd = pstdev(clean) or 1.0
    return {k: round(_clip((v - mu) / sd, -3.0, 3.0), 4) for k, v in values.items()}


HORIZON_META: dict[str, dict[str, Any]] = {
    "5d": {
        "label": "5 trading days",
        "trading_days": 5,
        "note": "Price history when available; otherwise five-day field on the quote row.",
    },
    "1m": {
        "label": "21 trading days",
        "trading_days": 21,
        "note": "Internal key `1m` is 21 sessions (~one month), not a calendar month.",
    },
    "3m": {
        "label": "63 trading days",
        "trading_days": 63,
        "note": "Internal key `3m` is 63 sessions (~one quarter).",
    },
}


def _return_for_with_source(
    sym: str,
    horizon: str,
    prices: dict[str, Any],
    quant_row: dict[str, Any] | None,
) -> tuple[float | None, str | None]:
    px = prices.get(sym) or {}
    returns = px.get("returns") or {}
    if horizon in returns and returns[horizon] is not None:
        return _as_float(returns[horizon]), "price_history"
    if horizon == "5d":
        value = _as_float(px.get("five_day_pct"))
        return (value, "price_five_day") if value is not None else (None, None)
    if horizon == "1m":
        value = _as_float(quant_row.get("Return_21d") if quant_row else None)
        return (value, "quant_return_21d") if value is not None else (None, None)
    if horizon == "3m":
        value = _as_float(quant_row.get("Return_63d") if quant_row else None)
        return (value, "quant_return_63d") if value is not None else (None, None)
    return None, None


def _return_for(sym: str, horizon: str, prices: dict[str, Any], quant_row: dict[str, Any] | None) -> float | None:
    value, _source = _return_for_with_source(sym, horizon, prices, quant_row)
    return value


def _return_source_mix_for_book(
    gw: dict[str, float],
    returns_by_symbol: dict[str, float],
    sources_by_symbol: dict[str, str],
) -> dict[str, Any]:
    mix: dict[str, int] = {}
    price_weight = 0.0
    covered = 0.0
    for sym, weight in gw.items():
        if weight <= 0.0005 or sym not in returns_by_symbol:
            continue
        covered += weight
        source = sources_by_symbol.get(sym) or "unknown"
        mix[source] = mix.get(source, 0) + 1
        if source in ("price_history", "price_five_day"):
            price_weight += weight
    return {
        "return_source_mix": mix,
        "price_coverage_weight": round(price_weight, 6),
        "price_coverage_share_of_invested": round(price_weight / covered, 4) if covered > 1e-9 else None,
    }


ATTRIBUTION_HORIZON_PREFERENCE: tuple[str, ...] = ("3m", "1m", "5d")


def _attribution_book_coverage(
    gw: dict[str, float],
    returns: dict[str, float],
) -> tuple[int, float]:
    names = 0
    weight = 0.0
    for sym, book_weight in gw.items():
        if book_weight <= 0.0005 or sym not in returns:
            continue
        names += 1
        weight += book_weight
    return names, weight


def _pick_attribution_horizon(
    gw: dict[str, float],
    returns_by_horizon: dict[str, dict[str, float]],
    *,
    min_names: int = 5,
    min_weight: float = 0.20,
    preference: tuple[str, ...] = ATTRIBUTION_HORIZON_PREFERENCE,
) -> str:
    """Prefer 3m (~63 sessions) for attribution; aligns with 3–12m alpha horizon."""
    best_horizon = preference[-1]
    best_weight = -1.0
    for horizon in preference:
        returns = returns_by_horizon.get(horizon) or {}
        names, weight = _attribution_book_coverage(gw, returns)
        if names >= min_names and weight >= min_weight:
            return horizon
        if weight > best_weight:
            best_weight = weight
            best_horizon = horizon
    return best_horizon


def _flow_raw(flow_row: dict[str, Any] | None) -> float:
    if not flow_row:
        return 0.0
    dpi = _as_float(flow_row.get("flow_dpi_pct") or flow_row.get("flow_pct_bot"))
    if dpi is not None:
        return _clip((dpi - 42.5) / 12.5, -2.0, 2.0)
    signal = str(flow_row.get("flow_signal") or "").lower()
    if signal == "buy":
        return 1.0
    if signal == "sell":
        return -1.0
    return 0.0


@lru_cache(maxsize=1024)
def _fundamental_info(symbol: str) -> dict[str, Any]:
    path = DATA_DIR / "fundamentals" / f"{symbol.upper()}.json"
    if not path.exists():
        return {}
    try:
        obj = json.loads(path.read_text())
    except Exception:
        return {}
    if isinstance(obj, dict) and isinstance(obj.get("info"), dict):
        return obj["info"]
    return {}


@lru_cache(maxsize=1)
def _etf_issuer_snapshot() -> dict[str, Any]:
    path = DATA_DIR / "risk_model" / "etf_issuer_holdings" / "latest.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _etf_issuer_row(symbol: str) -> dict[str, Any]:
    rows = (_etf_issuer_snapshot().get("by_symbol") or {})
    row = rows.get(symbol.upper()) if isinstance(rows, dict) else None
    return row if isinstance(row, dict) else {}


def _passive_raw(
    symbol: str,
    *,
    manager_count: float,
    current_weight: float,
    bucket: str,
) -> float:
    info = _fundamental_info(symbol)
    inst = _as_float(info.get("heldPercentInstitutions"), None)
    insider = _as_float(info.get("heldPercentInsiders"), 0.0) or 0.0
    market_cap = _as_float(info.get("marketCap") or info.get("nonDilutedMarketCap"), None)
    if inst is None:
        inst = 0.42 if bucket != "unmapped" else 0.25
    inst = _clip(inst, 0.0, 1.0)
    insider = _clip(insider, 0.0, 0.95)
    size_component = min(0.45, math.log(max(market_cap or 1.0, 1.0)) / 72.0)
    free_float_component = inst * max(0.2, 1.0 - insider)
    active_manager_offset = min(0.18, manager_count / 90.0)
    owned_size_context = min(0.12, current_weight * 2.5)
    fallback = free_float_component + size_component + owned_size_context - active_manager_offset
    etf_row = _etf_issuer_row(symbol)
    etf_ownership = _as_float(etf_row.get("issuer_ownership_pct"), None)
    etf_weight = _as_float(etf_row.get("aggregate_weight_pct"), 0.0) or 0.0
    fund_count = _as_float(etf_row.get("fund_count"), 0.0) or 0.0
    if etf_ownership is None or fund_count <= 0:
        return fallback
    ownership_component = min(2.75, math.log1p(max(0.0, etf_ownership)) * 1.25)
    weight_component = min(0.85, math.log1p(max(0.0, etf_weight)) / 3.0)
    breadth_component = min(0.45, fund_count / 18.0)
    return ownership_component + weight_component + breadth_component + fallback * 0.25


def _passive_detail(symbol: str, proxy_exposure: float) -> dict[str, Any]:
    etf_row = _etf_issuer_row(symbol)
    if etf_row:
        return {
            "source": "ETF issuer holdings + institutional fallback",
            "issuer": etf_row.get("issuer"),
            "fund_count": etf_row.get("fund_count"),
            "aggregate_weight_pct": etf_row.get("aggregate_weight_pct"),
            "etf_issuer_ownership_pct": etf_row.get("issuer_ownership_pct"),
            "shares_held": etf_row.get("shares_held"),
            "shares_outstanding": etf_row.get("shares_outstanding"),
            "funds": (etf_row.get("funds") or [])[:5],
            "proxy_exposure": round(proxy_exposure, 4),
        }
    info = _fundamental_info(symbol)
    return {
        "source": "THELMA institutional/free-float/size proxy",
        "held_percent_institutions": _as_float(info.get("heldPercentInstitutions"), None),
        "held_percent_insiders": _as_float(info.get("heldPercentInsiders"), None),
        "proxy_exposure": round(proxy_exposure, 4),
    }


def _path_inside(path: Path, root: Path) -> bool:
    try:
        resolved = path.resolve()
        root_resolved = root.resolve()
    except Exception:
        return False
    return resolved == root_resolved or root_resolved in resolved.parents


def _provider_paths() -> list[Path]:
    paths = [
        DATA_DIR / "risk_model" / "toraniko" / "latest.json",
        DATA_DIR / "risk_model" / "hornli_hsr" / "latest.json",
    ]
    for env_name in ("THELMA_RISK_PROVIDER_FILE", "TORANIKO_RISK_SNAPSHOT", "HSR_RISK_SNAPSHOT"):
        value = os.environ.get(env_name, "").strip()
        if value:
            paths.append(Path(value).expanduser())
    return paths


def _provider_path_allowed(path: Path) -> bool:
    return _path_inside(path, DATA_DIR / "risk_model")


def _parse_provider_as_of(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        if len(text) == 10:
            return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _validate_provider_snapshot(
    data: dict[str, Any],
    *,
    path: Path,
    universe: set[str],
) -> tuple[dict[str, Any] | None, str | None]:
    provider = str(data.get("provider") or "").lower().strip()
    if provider not in PROVIDER_ALLOWED_NAMES:
        return None, f"unsupported provider {provider or 'missing'}"
    if str(data.get("schema_version") or "") != PROVIDER_SCHEMA_VERSION:
        return None, "missing or unsupported schema_version"
    horizon = str(data.get("horizon") or "").lower().strip()
    if horizon not in PROVIDER_ALLOWED_HORIZONS:
        return None, f"unsupported horizon {horizon or 'missing'}"
    as_of = _parse_provider_as_of(data.get("as_of"))
    if as_of is None:
        return None, "missing or invalid as_of"
    age_days = (datetime.now(timezone.utc) - as_of.astimezone(timezone.utc)).total_seconds() / 86400.0
    if age_days > PROVIDER_MAX_STALENESS_DAYS:
        return None, f"stale provider snapshot ({age_days:.1f} days old)"
    sample_size = int(_as_float(data.get("sample_size"), 0) or 0)
    if sample_size < 20:
        return None, f"sample_size too small ({sample_size})"
    exposures = data.get("symbol_exposures")
    if not isinstance(exposures, dict) or not exposures:
        return None, "missing symbol_exposures"
    covered = {str(sym).upper() for sym in exposures if str(sym).upper() in universe}
    min_coverage = max(5, int(len(universe) * 0.25)) if universe else 1
    if len(covered) < min_coverage:
        return None, f"insufficient universe coverage ({len(covered)}/{len(universe)})"
    for sym, values in exposures.items():
        if not isinstance(values, dict):
            return None, f"invalid exposure row for {sym}"
        for factor in STYLE_FACTORS:
            if factor not in values:
                continue
            value = _as_float(values.get(factor), None)
            if value is None or abs(value) > 20:
                return None, f"out-of-range exposure {factor} for {sym}"
    regression = data.get("regression")
    if not isinstance(regression, dict) or not isinstance(regression.get("factor_returns"), dict):
        return None, "missing regression.factor_returns"
    for factor, value in regression.get("factor_returns", {}).items():
        if factor in STYLE_FACTORS:
            numeric = _as_float(value, None)
            if numeric is None or abs(numeric) > 100:
                return None, f"out-of-range factor return {factor}"
    data["_path"] = str(path)
    data["_validated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return data, None


def _load_provider_snapshots(universe: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    snapshots = []
    failures: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for path in _provider_paths():
        resolved = path.resolve()
        if resolved in seen or not resolved.exists():
            continue
        seen.add(resolved)
        if not _provider_path_allowed(resolved):
            failures.append({"path": str(resolved), "reason": "path outside data/risk_model"})
            continue
        try:
            data = json.loads(resolved.read_text())
        except Exception as exc:
            failures.append({"path": str(resolved), "reason": f"read failed: {exc}"})
            continue
        if isinstance(data, dict) and data.get("provider"):
            valid, reason = _validate_provider_snapshot(data, path=resolved, universe=universe)
            if valid is not None:
                snapshots.append(valid)
            else:
                failures.append({"path": str(resolved), "provider": data.get("provider"), "reason": reason})
    return snapshots, failures


def _apply_provider_exposures(
    exposures_by_symbol: dict[str, dict[str, float]],
    provider_snapshots: list[dict[str, Any]],
) -> None:
    for snapshot in provider_snapshots:
        for sym, exposures in (snapshot.get("symbol_exposures") or {}).items():
            symbol = str(sym).upper()
            if symbol not in exposures_by_symbol or not isinstance(exposures, dict):
                continue
            for factor in STYLE_FACTORS:
                value = _as_float(exposures.get(factor), None)
                if value is not None:
                    exposures_by_symbol[symbol][factor] = round(value, 4)


def _apply_provider_regressions(regressions: dict[str, Any], provider_snapshots: list[dict[str, Any]]) -> str | None:
    preferred_horizon = None
    for snapshot in provider_snapshots:
        regression = snapshot.get("regression")
        horizon = str(snapshot.get("horizon") or "1m")
        if isinstance(regression, dict) and regression.get("factor_returns"):
            regressions[horizon] = regression
            preferred_horizon = horizon
    return preferred_horizon


def _microstructure(row: dict[str, Any], flow_row: dict[str, Any] | None) -> dict[str, Any]:
    close = _as_float((row.get("price_structure") or {}).get("last_close"))
    volume = int((flow_row or {}).get("flow_total_volume") or 0)
    if volume >= 50_000_000:
        tier = "high"
        cost = 3
    elif volume >= 10_000_000:
        tier = "medium"
        cost = 8
    elif volume > 0:
        tier = "thin"
        cost = 18
    else:
        tier = "unknown"
        cost = None
    return {
        "liquidity_tier": tier,
        "flow_total_volume": volume or None,
        "last_close": close,
        "estimated_spread_cost_bps": cost,
        "warning": (
            "Bid/ask spread and market depth are not in the public snapshot; treat target deltas as sizing guidance."
            if cost is None
            else "Spread cost is a proxy from flow volume, not a live executable quote."
        ),
    }


def _hidden_factor_warning(symbol: str, exposures: dict[str, float], bucket: str) -> str:
    ranked = sorted(
        ((key, abs(value), value) for key, value in exposures.items() if key in STYLE_FACTORS),
        key=lambda item: item[1],
        reverse=True,
    )
    if not ranked:
        return "No dominant hidden factor detected."
    key, _, value = ranked[0]
    direction = "positive" if value >= 0 else "negative"
    if key == "AIBETA":
        return f"{symbol} is mainly a {direction} AI-beta bet before residual alpha."
    if key == "MOM11M":
        return f"{symbol} may be carrying a {direction} momentum bet that can reverse with the tape."
    if key == "RESVOL":
        return f"{symbol} carries residual-volatility risk beyond ordinary {bucket.replace('_', ' ')} exposure."
    if key == "HFOWN":
        return f"{symbol} is crowded in public 13F ownership; exit liquidity matters."
    if key == "PASSOWN":
        return f"{symbol} may be carrying passive/index rebalance-flow exposure beyond stock-specific alpha."
    if key == "SIZE":
        return f"{symbol} may be expressing mega-cap/size exposure more than pure stock-specific alpha."
    return f"{symbol} has dominant {key} exposure; separate that from stock-specific thesis."


def _factor_regression(
    symbols: list[str],
    exposures_by_symbol: dict[str, dict[str, float]],
    returns_by_symbol: dict[str, float],
    weights: dict[str, float],
) -> dict[str, Any]:
    rows = [
        sym for sym in symbols
        if sym in returns_by_symbol and all(f in exposures_by_symbol.get(sym, {}) for f in STYLE_FACTORS)
    ]
    if len(rows) < len(STYLE_FACTORS) + 2 or np is None:
        return {
            "status": "insufficient_cross_section",
            "factor_returns": {},
            "residuals": {},
            "r_squared": None,
            "sample_size": len(rows),
        }
    x = np.array([[1.0] + [float(exposures_by_symbol[sym][factor]) for factor in STYLE_FACTORS] for sym in rows])
    y = np.array([float(returns_by_symbol[sym]) for sym in rows])
    w = np.array([math.sqrt(max(0.01, float(weights.get(sym) or 0.01))) for sym in rows])
    x = np.nan_to_num(x, nan=0.0, posinf=3.0, neginf=-3.0)
    y = np.nan_to_num(y, nan=0.0, posinf=250.0, neginf=-250.0)
    w = np.nan_to_num(w, nan=0.1, posinf=1.0, neginf=0.1)
    xw = x * w[:, None]
    yw = y * w
    # Ridge regularization keeps correlated proxy factors from producing unstable
    # offsetting coefficients in smaller cross sections.
    ridge = 3.0 if len(rows) < 40 else 0.75
    penalty = np.eye(x.shape[1]) * ridge
    penalty[0, 0] = 0.0
    with np.errstate(all="ignore"):
        try:
            coef = np.linalg.solve(xw.T @ xw + penalty, xw.T @ yw)
        except np.linalg.LinAlgError:
            coef, *_ = np.linalg.lstsq(xw, yw, rcond=None)
        pred = x @ coef
    residual = y - pred
    if not (np.all(np.isfinite(coef)) and np.all(np.isfinite(pred)) and np.all(np.isfinite(residual))):
        return {
            "status": "unstable_cross_section",
            "factor_returns": {},
            "residuals": {},
            "r_squared": None,
            "sample_size": len(rows),
        }
    total_var = float(np.sum((y - y.mean()) ** 2)) or 1.0
    r2 = 1.0 - float(np.sum(residual ** 2)) / total_var
    return {
        "status": "ok",
        "intercept_return_pct": round(float(coef[0]), 4),
        "factor_returns": {
            factor: round(float(coef[i + 1]), 4) for i, factor in enumerate(STYLE_FACTORS)
        },
        "residuals": {sym: round(float(residual[i]), 4) for i, sym in enumerate(rows)},
        "predicted_returns": {sym: round(float(pred[i]), 4) for i, sym in enumerate(rows)},
        "r_squared": round(_clip(r2, -1.0, 1.0), 4),
        "sample_size": len(rows),
    }


def _portfolio_exposure(
    gw: dict[str, float],
    exposures_by_symbol: dict[str, dict[str, float]],
    quant_by_symbol: dict[str, dict[str, Any]],
) -> tuple[dict[str, float], float]:
    out: dict[str, float] = {factor: 0.0 for factor in STYLE_FACTORS}
    beta = 0.0
    for sym, weight in gw.items():
        exp = exposures_by_symbol.get(sym) or {}
        for factor in STYLE_FACTORS:
            out[factor] += float(weight) * float(exp.get(factor) or 0.0)
        raw_beta = _as_float((quant_by_symbol.get(sym) or {}).get("Beta_to_SPY"), 1.0) or 1.0
        beta += float(weight) * raw_beta
    return ({k: round(v, 4) for k, v in out.items()}, round(beta, 4))


def _limit_breaches(
    exposure: dict[str, float],
    beta: float,
    gw: dict[str, float],
    benchmark_beta: float = 1.0,
) -> list[dict[str, Any]]:
    semis_weight = sum(w for s, w in gw.items() if bucket_for(s) == "semis_ai_hardware")
    limits = [
        ("MKTBETA", beta - benchmark_beta, 0.25, "Portfolio beta is outside the configured benchmark-relative beta budget."),
        ("AIBETA", exposure.get("AIBETA", 0.0), 0.68, "AI theme exposure is above the intended risk budget."),
        ("MOM11M", exposure.get("MOM11M", 0.0), 0.75, "Momentum exposure is high enough to drive returns."),
        ("RESVOL", exposure.get("RESVOL", 0.0), 0.55, "Residual-volatility exposure is high."),
        ("HFOWN", exposure.get("HFOWN", 0.0), 0.70, "13F crowding is high."),
        ("PASSOWN", exposure.get("PASSOWN", 0.0), 0.65, "Passive/index crowding proxy is high."),
        ("SEMIS_BUCKET", semis_weight, 0.30, "Semis/networking/HBM bucket weight is above the soft cap."),
    ]
    breaches = []
    for key, value, limit, note in limits:
        magnitude = abs(value) if key in {"MKTBETA", "MOM11M", "RESVOL", "HFOWN"} else value
        if magnitude > limit:
            breaches.append(
                {
                    "factor": key,
                    "current": round(value, 4),
                    "limit": limit,
                    "excess": round(magnitude - limit, 4),
                    "severity": "hard_stop" if magnitude > limit * 1.35 else "size_cap",
                    "note": note,
                }
            )
    return breaches


def _provider_residuals_match_returns(
    gw: dict[str, float],
    returns_by_symbol: dict[str, float],
    regression: dict[str, Any],
) -> bool:
    predicted = regression.get("predicted_returns") or {}
    residuals = regression.get("residuals") or {}
    if not predicted or not residuals:
        return False
    for sym, weight in gw.items():
        if weight <= 0.0005:
            continue
        ret = returns_by_symbol.get(sym)
        if ret is None:
            continue
        pred = predicted.get(sym)
        eps = residuals.get(sym)
        if pred is None or eps is None:
            return False
        if abs(float(ret) - float(pred) - float(eps)) > max(0.35, abs(float(ret)) * 0.2):
            return False
    return True


def _attribution(
    gw: dict[str, float],
    returns_by_symbol: dict[str, float],
    exposures_by_symbol: dict[str, dict[str, float]],
    regression: dict[str, Any],
    *,
    gross_weight: float | None = None,
) -> dict[str, Any]:
    """Portfolio P&L attribution using the same price returns as the headline return."""
    factor_returns = regression.get("factor_returns") or {}
    factor_contrib = {factor: 0.0 for factor in STYLE_FACTORS}
    actual = 0.0
    covered = 0.0
    for sym, weight in gw.items():
        if weight <= 0.0005:
            continue
        ret = returns_by_symbol.get(sym)
        if ret is None:
            continue
        actual += weight * ret
        covered += weight
        exp = exposures_by_symbol.get(sym) or {}
        for factor, factor_return in factor_returns.items():
            if factor not in STYLE_FACTORS:
                continue
            factor_contrib[factor] += weight * float(exp.get(factor) or 0.0) * float(factor_return or 0.0)

    gross = float(gross_weight) if gross_weight and gross_weight > 0 else 1.0
    cash_weight = max(0.0, gross - covered)
    # Implicit cash earns 0%: full-book return equals sum of equity leg returns.
    return_on_gross = actual
    return_on_invested = actual / covered if covered > 1e-9 else None
    intercept = float(regression.get("intercept_return_pct") or 0.0)
    intercept_contrib = intercept * covered
    factor_total = intercept_contrib + sum(factor_contrib.values())

    if _provider_residuals_match_returns(gw, returns_by_symbol, regression):
        residual = sum(
            weight * float((regression.get("residuals") or {}).get(sym) or 0.0)
            for sym, weight in gw.items()
            if weight > 0.0005 and returns_by_symbol.get(sym) is not None
        )
        method = "weighted_provider_residuals"
    else:
        residual = actual - factor_total
        method = "holdings_factor_model_reconciled"

    unexplained = actual - factor_total - residual
    factor_rows = []
    if abs(intercept_contrib) >= 0.005:
        factor_rows.append(
            {
                "factor": "INTERCEPT",
                "label": "Cross-section intercept",
                "contribution_pct": round(intercept_contrib, 4),
            }
        )
    factor_rows.extend(
        {
            "factor": factor,
            "label": _factor_label(factor),
            "contribution_pct": round(value, 4),
        }
        for factor, value in sorted(factor_contrib.items(), key=lambda kv: abs(kv[1]), reverse=True)
        if abs(value) >= 0.005
    )
    displayed_factor_total = sum(row["contribution_pct"] for row in factor_rows)
    residual_tone = "constructive" if residual >= 0 else "warning"
    if method == "holdings_factor_model_reconciled" and abs(unexplained) > 0.05:
        residual_tone = "warning"

    return {
        "actual_return_pct": round(return_on_gross, 4),
        "return_on_invested_pct": round(return_on_invested, 4) if return_on_invested is not None else None,
        "weighted_return_pct": round(actual, 4),
        "coverage_weight": round(covered, 4),
        "gross_weight": round(gross, 4),
        "cash_weight": round(cash_weight, 4),
        "factor_contribution_pct": round(displayed_factor_total, 4),
        "residual_contribution_pct": round(residual, 4),
        "unexplained_pct": round(unexplained, 4),
        "factors": factor_rows[:8],
        "decomposition_method": method,
        "decomposition_status": "ok" if abs(unexplained) < 0.05 else "reconciled",
        "regression_status": regression.get("status"),
        "regression_sample_size": regression.get("sample_size"),
        "return_basis": "model_book_static_weights",
        "is_realized_pnl": False,
        "headline_label": "model_book_return",
        "interpretation": "Today's weights × returns (cash 0%). Not account P&L. Residual = after factors.",
    }


def _covariance_summary(
    gw: dict[str, float],
    exposures_by_symbol: dict[str, dict[str, float]],
    quant_by_symbol: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    factor_var = {
        factor: (sum(float(gw.get(sym) or 0.0) * float(exp.get(factor) or 0.0) for sym, exp in exposures_by_symbol.items()) * vol) ** 2
        for factor, vol in FACTOR_VOL_ESTIMATES.items()
    }
    specific_var = 0.0
    symbol_vars: dict[str, float] = {}
    for sym, weight in gw.items():
        q = quant_by_symbol.get(sym) or {}
        spec_vol = _as_float(q.get("GARCH_Vol"), 0.35) or 0.35
        symbol_vars[sym] = spec_vol ** 2
        specific_var += (weight * spec_vol) ** 2
    common_var = sum(factor_var.values())
    total_var = common_var + specific_var
    total_vol = math.sqrt(total_var) if total_var > 0 else 0.0
    factor_rows = [
        {
            "factor": factor,
            "label": _factor_label(factor),
            "risk_share_pct": round((value / total_var) * 100.0, 2) if total_var else 0.0,
        }
        for factor, value in sorted(factor_var.items(), key=lambda kv: kv[1], reverse=True)
        if value > 0
    ]

    pairs = []
    holdings = [sym for sym, weight in gw.items() if weight > 0 and sym in exposures_by_symbol]
    for i, a in enumerate(holdings):
        for b in holdings[i + 1 :]:
            exp_a = exposures_by_symbol.get(a) or {}
            exp_b = exposures_by_symbol.get(b) or {}
            common_cov = sum(
                float(exp_a.get(f) or 0.0) * float(exp_b.get(f) or 0.0) * (vol ** 2)
                for f, vol in FACTOR_VOL_ESTIMATES.items()
            )
            var_a = sum((float(exp_a.get(f) or 0.0) * vol) ** 2 for f, vol in FACTOR_VOL_ESTIMATES.items()) + symbol_vars.get(a, 0.12)
            var_b = sum((float(exp_b.get(f) or 0.0) * vol) ** 2 for f, vol in FACTOR_VOL_ESTIMATES.items()) + symbol_vars.get(b, 0.12)
            corr = common_cov / math.sqrt(max(0.0001, var_a * var_b))
            shared = sorted(
                (
                    {
                        "factor": f,
                        "label": _factor_label(f),
                        "score": round(float(exp_a.get(f) or 0.0) * float(exp_b.get(f) or 0.0) * (vol ** 2), 4),
                    }
                    for f, vol in FACTOR_VOL_ESTIMATES.items()
                ),
                key=lambda row: abs(row["score"]),
                reverse=True,
            )[:3]
            pairs.append(
                {
                    "symbols": [a, b],
                    "factor_correlation": round(corr, 4),
                    "shared_factors": shared,
                }
            )
    pairs.sort(key=lambda row: abs(row["factor_correlation"]), reverse=True)
    return {
        "status": "proxy",
        "annualized_portfolio_vol_estimate": round(total_vol * 100.0, 2),
        "common_factor_risk_share_pct": round((common_var / total_var) * 100.0, 2) if total_var else 0.0,
        "specific_risk_share_pct": round((specific_var / total_var) * 100.0, 2) if total_var else 0.0,
        "top_factor_risk": factor_rows[:6],
        "top_correlated_pairs": pairs[:8],
        "method": "Diagonal factor covariance proxy plus symbol-specific GARCH volatility.",
    }


def _optimizer(
    gw: dict[str, float],
    model_rows: list[dict[str, Any]],
    breaches: list[dict[str, Any]],
    exposures_by_symbol: dict[str, dict[str, float]],
) -> dict[str, Any]:
    proposed = [
        {
            "symbol": row.get("symbol"),
            "delta_weight": row.get("recommended_delta_weight"),
            "expected_return_pct": row.get("expected_return_pct"),
            "constraint_severity": row.get("constraint_severity"),
        }
        for row in sorted(model_rows, key=lambda r: abs(float(r.get("recommended_delta_weight") or 0.0)), reverse=True)
        if abs(float(row.get("recommended_delta_weight") or 0.0)) >= 0.0005
    ][:8]
    hedge_suggestions = []
    for breach in breaches:
        factor = breach["factor"]
        contributors = sorted(
            (
                {
                    "symbol": sym,
                    "weight": round(weight, 6),
                    "exposure": round(float((exposures_by_symbol.get(sym) or {}).get(factor.replace("_BUCKET", "")) or 0.0), 4),
                    "contribution": round(weight * abs(float((exposures_by_symbol.get(sym) or {}).get(factor.replace("_BUCKET", "")) or 0.0)), 6),
                }
                for sym, weight in gw.items()
            ),
            key=lambda row: row["contribution"],
            reverse=True,
        )[:3]
        if factor == "MKTBETA":
            hedge = "Use SPY/QQQ hedge basket or trim high-beta longs before adding exposure."
        elif factor == "SEMIS_BUCKET":
            hedge = "Trim semis/networking/HBM leaders or pair adds with lower-semis exposure."
        elif factor == "AIBETA":
            hedge = "Pair AI-platform adds with non-AI cash/hedge basket or reduce the highest AI-beta name."
        elif factor == "RESVOL":
            hedge = "Prefer smaller add size, wider review, or reduce high residual-vol names."
        else:
            hedge = f"Neutralize {factor} with trims in the largest contributors before increasing gross risk."
        hedge_suggestions.append(
            {
                "factor": factor,
                "severity": breach["severity"],
                "suggestion": hedge,
                "top_contributors": contributors,
            }
        )
    return {
        "status": "heuristic_first_pass",
        "objective": "Maximize expected alpha subject to beta, style, theme, crowding, and bucket budgets.",
        "solver": "constraint-aware ranking with hedge suggestions; full quadratic optimizer is a next step.",
        "proposed_trade_count": len(proposed),
        "candidate_actions": proposed,
        "hedge_suggestions": hedge_suggestions,
        "hard_rule": "If a hard-stop factor breach is present, proposed adds should be reviewed with a hedge basket first.",
    }


def _factor_label(key: str) -> str:
    labels = {row["key"]: row["label"] for row in FACTOR_TAXONOMY}
    if key == "SEMIS_BUCKET":
        return "Semis Bucket"
    return labels.get(key, key.replace("_", " ").title())


def _top_factor_exposures(exposures: dict[str, float]) -> list[dict[str, Any]]:
    return [
        {"factor": key, "label": _factor_label(key), "exposure": round(value, 4)}
        for key, value in sorted(exposures.items(), key=lambda kv: abs(kv[1]), reverse=True)[:5]
    ]


def build_factor_risk_model(
    *,
    gw: dict[str, float],
    prices: dict[str, Any],
    quant: dict[str, Any] | None,
    consensus: dict[str, SymbolConsensus],
    model_targets: dict[str, Any] | None,
    flow_signal_portfolio: dict[str, Any] | None,
    portfolio_benchmark: dict[str, Any] | None,
    today: str,
    benchmark_beta: float = 1.0,
) -> dict[str, Any]:
    quant_by_symbol = _quant_index(quant)
    flow_by_symbol = _flow_index(flow_signal_portfolio)
    target_by_symbol = _target_index(model_targets)
    universe = sorted(set(quant_by_symbol) | set(target_by_symbol) | set(gw))

    raw = {factor: {} for factor in STYLE_FACTORS}
    for sym in universe:
        q = quant_by_symbol.get(sym) or {}
        target = target_by_symbol.get(sym) or {}
        consensus_row = consensus.get(sym)
        bucket = target.get("bucket") or bucket_for(sym)
        current_w = float(target.get("current_weight") or gw.get(sym, 0.0) or 0.0)
        manager_count = float(target.get("manager_count") or (consensus_row.common_manager_count if consensus_row else 0) or 0)
        peer_w = float(target.get("peer_avg_weight") or (consensus_row.peer_avg_weight if consensus_row else 0) or 0)
        beta = _as_float(q.get("Beta_to_SPY"), 1.0) or 1.0
        mom = (_as_float(q.get("Momentum_Score"), 0.0) or 0.0) + (_as_float(q.get("Return_63d"), 0.0) or 0.0) / 50.0
        resvol = _as_float(q.get("GARCH_Vol"), None)
        if resvol is None:
            resvol = abs(_as_float((target.get("investor_risk") or {}).get("downside_to_floor_pct"), 0.0) or 0.0) / 100.0
        size_proxy = math.log1p(max(0.0, manager_count)) + current_w * 8.0
        if bucket in {"ai_platforms", "semis_ai_hardware"}:
            size_proxy += 0.35
        hfown = manager_count + peer_w * 65.0
        aibeta = (1.0 if bucket in AI_THESIS_BUCKETS else 0.0) + (float(target.get("company_score") or 0.0) / 140.0)
        raw["MKTBETA"][sym] = beta - 1.0
        raw["MOM11M"][sym] = mom
        raw["RESVOL"][sym] = resvol
        raw["SIZE"][sym] = size_proxy
        raw["HFOWN"][sym] = hfown
        raw["PASSOWN"][sym] = _passive_raw(sym, manager_count=manager_count, current_weight=current_w, bucket=bucket)
        raw["FLOWDPI"][sym] = _flow_raw(flow_by_symbol.get(sym) or target.get("flow_context"))
        raw["AIBETA"][sym] = aibeta
        raw["QUALITY_VALUE"][sym] = _as_float(q.get("Quality_Value_Score"), 0.0) or 0.0

    z = {factor: _zscore(values) for factor, values in raw.items()}
    exposures_by_symbol = {
        sym: {factor: z[factor].get(sym, 0.0) for factor in STYLE_FACTORS}
        for sym in universe
    }
    provider_snapshots, provider_validation_failures = _load_provider_snapshots(set(universe))
    _apply_provider_exposures(exposures_by_symbol, provider_snapshots)
    returns_by_horizon: dict[str, dict[str, float]] = {}
    return_sources_by_horizon: dict[str, dict[str, str]] = {}
    regressions: dict[str, Any] = {}
    weights = {sym: max(float(gw.get(sym) or 0.0), 0.01) for sym in universe}
    for horizon in ("5d", "1m", "3m"):
        returns = {}
        sources: dict[str, str] = {}
        for sym in universe:
            value, source = _return_for_with_source(sym, horizon, prices, quant_by_symbol.get(sym))
            if value is not None:
                returns[sym] = value
                if source:
                    sources[sym] = source
        returns_by_horizon[horizon] = returns
        return_sources_by_horizon[horizon] = sources
        regressions[horizon] = _factor_regression(universe, exposures_by_symbol, returns, weights)
    provider_horizon = _apply_provider_regressions(regressions, provider_snapshots)

    portfolio_exposure, raw_beta = _portfolio_exposure(gw, exposures_by_symbol, quant_by_symbol)
    breaches = _limit_breaches(portfolio_exposure, raw_beta, gw, benchmark_beta=benchmark_beta)
    attribution_horizon = _pick_attribution_horizon(gw, returns_by_horizon)
    attribution_returns = returns_by_horizon.get(attribution_horizon, {})
    holdings = [sym for sym, weight in gw.items() if weight > 0.0005 and sym in attribution_returns]
    holdings_regression = _factor_regression(
        holdings,
        exposures_by_symbol,
        attribution_returns,
        {sym: max(float(gw.get(sym) or 0.0), 0.01) for sym in holdings},
    )
    if holdings_regression.get("status") != "ok":
        holdings_regression = regressions.get(attribution_horizon, {}) or {}
    gross_weight = 1.0
    attribution = _attribution(
        gw,
        attribution_returns,
        exposures_by_symbol,
        holdings_regression,
        gross_weight=gross_weight,
    )
    horizon_meta = HORIZON_META.get(attribution_horizon, {})
    attribution.update(
        {
            "horizon_key": attribution_horizon,
            "horizon_label": horizon_meta.get("label") or attribution_horizon,
            "horizon_trading_days": horizon_meta.get("trading_days"),
            "horizon_note": horizon_meta.get("note"),
            "provider_snapshot_horizon": provider_horizon,
            "horizon_selection": "book_coverage_preference_3m_1m_5d",
            **_return_source_mix_for_book(
                gw,
                attribution_returns,
                return_sources_by_horizon.get(attribution_horizon, {}),
            ),
        }
    )
    covariance = _covariance_summary(gw, exposures_by_symbol, quant_by_symbol)

    symbol_rows = []
    for sym in universe:
        target = target_by_symbol.get(sym) or {}
        flow_row = flow_by_symbol.get(sym) or target.get("flow_context")
        exposures = exposures_by_symbol.get(sym) or {}
        symbol_rows.append(
            {
                "symbol": sym,
                "bucket": target.get("bucket") or bucket_for(sym),
                "current_weight": round(
                    float(gw.get(sym) or target.get("model_target_weight") or target.get("current_weight") or 0.0),
                    6,
                ),
                "model_target_weight": target.get("model_target_weight"),
                "top_factor_exposures": _top_factor_exposures(exposures),
                "exposures": {k: round(v, 4) for k, v in exposures.items()},
                "raw_beta": round((_as_float((quant_by_symbol.get(sym) or {}).get("Beta_to_SPY"), 1.0) or 1.0), 4),
                "returns": {
                    horizon: returns_by_horizon.get(horizon, {}).get(sym)
                    for horizon in ("5d", "1m", "3m")
                    if returns_by_horizon.get(horizon, {}).get(sym) is not None
                },
                "predicted_return_pct": (regressions.get(attribution_horizon, {}).get("predicted_returns") or {}).get(sym),
                "residual_return_pct": (regressions.get(attribution_horizon, {}).get("residuals") or {}).get(sym),
                "hidden_factor_warning": _hidden_factor_warning(sym, exposures, target.get("bucket") or bucket_for(sym)),
                "microstructure": _microstructure(target, flow_row),
                "passive_ownership_proxy": next(
                    (
                        (snapshot.get("passive_ownership_proxy") or {}).get(sym)
                        for snapshot in provider_snapshots
                        if (snapshot.get("passive_ownership_proxy") or {}).get(sym)
                    ),
                    _passive_detail(sym, float(exposures.get("PASSOWN", 0.0) or 0.0)),
                ),
            }
        )
    symbol_rows.sort(key=lambda row: abs(float(row.get("current_weight") or 0.0)), reverse=True)

    model_rows = (model_targets or {}).get("rows") if isinstance(model_targets, dict) else []
    optimizer = _optimizer(gw, model_rows or [], breaches, exposures_by_symbol)
    return {
        "as_of": today,
        "version": "2026-05-factor-risk-v3",
        "status": "open_factor_model" if provider_snapshots else "proxy_model_with_open_adapters",
        "methodology": (
            "THELMA factor risk decomposes returns into standardized public-data factor exposures, "
            "estimated factor returns, and residual stock-specific return. Toraniko snapshots are consumed "
            "when present; Hornli HSR snapshots can be joined through the same adapter. This is not licensed Barra data."
        ),
        "formula": "r_i,t = x_i,t' f_t + epsilon_i,t; Sigma = B Omega B' + Delta",
        "source_integrations": _source_integrations(provider_snapshots, provider_validation_failures),
        "provider_snapshots": [
            {
                "provider": row.get("provider"),
                "status": row.get("status"),
                "as_of": row.get("as_of"),
                "horizon": row.get("horizon"),
                "sample_size": row.get("sample_size"),
                "path": row.get("_path"),
            }
            for row in provider_snapshots
        ],
        "provider_validation_failures": provider_validation_failures,
        "factor_taxonomy": FACTOR_TAXONOMY,
        "pipeline_operators": [
            "load",
            "provider_coverage_check",
            "toraniko_snapshot_join",
            "hornli_hsr_snapshot_join",
            "cross_section",
            "pct_change",
            "rolling_std",
            "rolling_beta",
            "z_score",
            "winsorize",
            "neutralize_by_group",
            "weighted_least_squares",
            "covariance_assemble",
            "constraint_solve",
        ],
        "portfolio": {
            "raw_beta_to_spy": raw_beta,
            "benchmark_beta": benchmark_beta,
            "active_beta_to_spy": round(raw_beta - benchmark_beta, 4),
            "factor_exposures": [
                {
                    "factor": factor,
                    "label": _factor_label(factor),
                    "exposure": value,
                    "limit": next((b["limit"] for b in breaches if b["factor"] == factor), None),
                }
                for factor, value in sorted(portfolio_exposure.items(), key=lambda kv: abs(kv[1]), reverse=True)
            ],
            "bucket_exposures": [
                {"bucket": bucket, "weight": round(sum(w for sym, w in gw.items() if bucket_for(sym) == bucket), 6)}
                for bucket in sorted({bucket_for(sym) for sym in gw})
            ],
            "limit_breaches": breaches,
        },
        "factor_returns": regressions,
        "attribution": {"horizon": attribution_horizon, **attribution},
        "covariance": covariance,
        "pre_trade_optimizer": optimizer,
        "symbols": symbol_rows,
        "failure_modes": [
            {
                "title": "Hidden Factor Bets",
                "detail": "A name can look like alpha when it is really momentum, AI beta, size, or crowding exposure.",
            },
            {
                "title": "Microstructure Traps",
                "detail": "Last-trade and flow proxies are not executable quotes; live spread and depth still matter.",
            },
            {
                "title": "Correlation Clustering",
                "detail": "Two names can look diversified by ticker count while sharing the same factor loadings.",
            },
        ],
        "data_gaps": [
            "No licensed Barra factor files.",
            "PASSOWN issuer holdings are active for current public SPDR files across 21 fresh funds; institutional/free-float fallback covers symbols outside that issuer coverage.",
            "No live bid/ask depth or realized execution cost feed in the public snapshot.",
        ],
    }
