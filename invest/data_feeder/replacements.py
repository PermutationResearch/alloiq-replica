"""Deterministic substitutes for stale or unusable data-feeder symbols."""
from __future__ import annotations

from typing import Any, Iterable, Mapping

import pandas as pd


MIN_REPLACEMENT_DOLLAR_VOLUME_90D = 1_000_000.0
REPLACEMENT_MIN_HISTORY_DAYS = 252
ALLOWED_DUPLICATE_REPLACEMENTS: frozenset[str] = frozenset()

_POLICY_MODE = "theme_substitute_when_source_price_history_unavailable"
_SOURCE_REASON = "missing_yfinance_price_panel"
_DEFAULT_SELECTION_RULE = (
    "Prefer a working thematic substitute with yfinance OHLCV, 1Y history, "
    "minimum 90D dollar volume, and category metadata."
)
_SELECTION_RULES = {
    "space": (
        "Prefer a working space-related equity with yfinance OHLCV, 1Y history, "
        "minimum 90D dollar volume, and category metadata."
    ),
    "robotics_automation": (
        "Prefer a working robotics, automation, actuator, or motion-control equity "
        "with yfinance OHLCV, 1Y history, minimum 90D dollar volume, and category metadata."
    ),
    "compute_power_energy": (
        "Prefer a working compute-power energy equity with yfinance OHLCV, 1Y history, "
        "minimum 90D dollar volume, and category metadata."
    ),
}

UNUSABLE_TICKER_REPLACEMENTS: dict[str, dict[str, str]] = {
    "AL": {
        "ticker": "LUNR",
        "theme": "space",
        "reason": "Yahoo price panel missing; replace with lunar infrastructure exposure.",
    },
    "AMED": {
        "ticker": "ASTS",
        "theme": "space",
        "reason": "Yahoo price panel missing; replace with space-based broadband exposure.",
    },
    "ANSS": {
        "ticker": "RDW",
        "theme": "space",
        "reason": "Yahoo price panel missing; replace with space systems/infrastructure exposure.",
    },
    "BITF": {
        "ticker": "PL",
        "theme": "space",
        "reason": "Yahoo price panel missing; replace with satellite data exposure.",
    },
    "CIVI": {
        "ticker": "SPIR",
        "theme": "space",
        "reason": "Yahoo price panel missing; replace with satellite/weather data exposure.",
    },
    "FI": {
        "ticker": "BKSY",
        "theme": "space",
        "reason": "Yahoo price panel missing; replace with space-based geospatial imagery exposure.",
    },
    "GMS": {
        "ticker": "SATL",
        "theme": "space",
        "reason": "Yahoo price panel missing; replace with satellite-communications exposure.",
    },
    "HES": {
        "ticker": "NNE",
        "theme": "compute_power_energy",
        "reason": "Yahoo price panel missing; replace with advanced nuclear compute-power exposure.",
    },
    "INFA": {
        "ticker": "SYM",
        "theme": "robotics_automation",
        "reason": "Yahoo price panel missing; replace with warehouse robotics exposure.",
    },
    "K": {
        "ticker": "ATS",
        "theme": "robotics_automation",
        "reason": "Yahoo price panel missing; replace with factory automation exposure.",
    },
    "NEP": {
        "ticker": "OKLO",
        "theme": "compute_power_energy",
        "reason": "Yahoo price panel missing; replace with nuclear compute-power exposure.",
    },
    "PARA": {
        "ticker": "SMR",
        "theme": "compute_power_energy",
        "reason": "Yahoo price panel missing; replace with small modular reactor exposure.",
    },
    "REVG": {
        "ticker": "ABBNY",
        "theme": "robotics_automation",
        "reason": "Yahoo price panel missing; replace with robotics, motion, and grid automation exposure.",
    },
    "SHAZW": {
        "ticker": "FANUY",
        "theme": "robotics_automation",
        "reason": "Yahoo price panel missing; replace with industrial robotics exposure.",
    },
    "SKX": {
        "ticker": "ROK",
        "theme": "robotics_automation",
        "reason": "Yahoo price panel missing; replace with industrial automation and motion-control exposure.",
    },
    "SMLR": {
        "ticker": "UEC",
        "theme": "compute_power_energy",
        "reason": "Yahoo price panel missing; replace with uranium supply exposure.",
    },
    "TRUE": {
        "ticker": "NXE",
        "theme": "compute_power_energy",
        "reason": "Yahoo price panel missing; replace with uranium development exposure.",
    },
}


def _symbol(value: Any) -> str:
    return str(value or "").upper().strip()


def replacement_policy_for(meta: Mapping[str, str]) -> dict[str, Any]:
    theme_bucket = str(meta.get("theme") or "thematic_replacement")
    return {
        "mode": _POLICY_MODE,
        "source_reason": str(meta.get("source_reason") or _SOURCE_REASON),
        "selection_rule": str(
            meta.get("selection_rule")
            or _SELECTION_RULES.get(theme_bucket, _DEFAULT_SELECTION_RULE)
        ),
        "liquidity_check": {
            "metric": "Dollar_Volume_90D",
            "operator": ">=",
            "minimum": MIN_REPLACEMENT_DOLLAR_VOLUME_90D,
            "history_metric": "Return_252d",
            "minimum_history_days": REPLACEMENT_MIN_HISTORY_DAYS,
        },
        "theme_bucket": theme_bucket,
    }


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except Exception:
        return None
    return out if pd.notna(out) else None


def _candidate_score(meta: Mapping[str, str]) -> dict[str, Any]:
    return {
        "status": "candidate",
        "accepted": False,
        "score": 0,
        "has_category_metadata": bool(meta.get("theme")),
        "has_minimum_liquidity": None,
        "has_one_year_history": None,
        "dollar_volume_90d": None,
        "return_252d": None,
        "minimum_dollar_volume_90d": MIN_REPLACEMENT_DOLLAR_VOLUME_90D,
    }


def apply_ticker_replacements(
    frame: pd.DataFrame,
    tickers: Iterable[str] | None,
    *,
    replacements: Mapping[str, Mapping[str, str]] = UNUSABLE_TICKER_REPLACEMENTS,
) -> tuple[pd.DataFrame, list[str], list[dict[str, Any]]]:
    """Drop stale symbols and add deterministic thematic substitutes before fetch."""
    base = frame.copy() if frame is not None else pd.DataFrame()
    ticker_list = [_symbol(ticker) for ticker in tickers or [] if _symbol(ticker)]
    if base.empty and ticker_list:
        base = pd.DataFrame({"Ticker": ticker_list})
    if "Ticker" not in base.columns:
        return base, ticker_list, []

    base["Ticker"] = base["Ticker"].map(_symbol)
    present = {ticker for ticker in base["Ticker"] if ticker}
    applied: list[dict[str, Any]] = []
    stale_symbols = {ticker for ticker in set(ticker_list) | present if ticker in replacements}
    if not stale_symbols:
        base_symbols = [ticker for ticker in base["Ticker"] if ticker]
        return base, list(dict.fromkeys(ticker_list or base_symbols)), applied

    for stale in sorted(stale_symbols):
        meta = replacements[stale]
        replacement = _symbol(meta.get("ticker"))
        if not replacement:
            continue
        theme = str(meta.get("theme") or "thematic_replacement")
        reason = str(meta.get("reason") or "source ticker unavailable")
        applied.append(
            {
                "source_ticker": stale,
                "replacement_ticker": replacement,
                "theme": theme,
                "reason": reason,
                "replacement_policy": replacement_policy_for(meta),
                "substitute_score": _candidate_score(meta),
            }
        )
        if replacement not in present:
            base = pd.concat(
                [
                    base,
                    pd.DataFrame(
                        [
                            {
                                "Ticker": replacement,
                                "Replacement_For": stale,
                                "Replacement_Theme": theme,
                                "Replacement_Reason": reason,
                            }
                        ]
                    ),
                ],
                ignore_index=True,
            )
            present.add(replacement)

    base = base.loc[~base["Ticker"].isin(stale_symbols)].copy()
    normalized_tickers: list[str] = []
    for ticker in ticker_list:
        if ticker in replacements:
            replacement = _symbol(replacements[ticker].get("ticker"))
            if replacement:
                normalized_tickers.append(replacement)
        else:
            normalized_tickers.append(ticker)
    for ticker in base["Ticker"]:
        if ticker:
            normalized_tickers.append(ticker)

    return base, list(dict.fromkeys(normalized_tickers)), applied


def score_ticker_replacements(
    replacements: Iterable[Mapping[str, Any]],
    price_frame: pd.DataFrame,
    *,
    minimum_dollar_volume: float = MIN_REPLACEMENT_DOLLAR_VOLUME_90D,
) -> tuple[list[dict[str, Any]], set[str]]:
    """Accept replacement candidates only when price coverage and liquidity are present."""
    if price_frame is None or price_frame.empty or "Ticker" not in price_frame.columns:
        rows: dict[str, Mapping[str, Any]] = {}
    else:
        rows = {
            _symbol(row.get("Ticker")): row
            for _, row in price_frame.iterrows()
            if _symbol(row.get("Ticker"))
        }

    scored: list[dict[str, Any]] = []
    rejected: set[str] = set()
    for replacement in replacements:
        item = dict(replacement)
        replacement_ticker = _symbol(item.get("replacement_ticker"))
        row = rows.get(replacement_ticker, {})
        policy = dict(
            item.get("replacement_policy")
            or replacement_policy_for({"theme": str(item.get("theme") or "")})
        )
        theme = str(item.get("theme") or "")
        dollar_volume = _safe_float(row.get("Dollar_Volume_90D"))
        return_252d = _safe_float(row.get("Return_252d"))
        has_category_metadata = bool(theme) and policy.get("theme_bucket") == theme
        has_minimum_liquidity = dollar_volume is not None and dollar_volume >= minimum_dollar_volume
        has_one_year_history = return_252d is not None
        accepted = bool(has_category_metadata and has_minimum_liquidity and has_one_year_history)
        score = (
            (40 if has_category_metadata else 0)
            + (35 if has_minimum_liquidity else 0)
            + (25 if has_one_year_history else 0)
        )
        item["replacement_policy"] = policy
        item["substitute_score"] = {
            "status": "accepted" if accepted else "rejected",
            "accepted": accepted,
            "score": score,
            "has_category_metadata": has_category_metadata,
            "has_minimum_liquidity": has_minimum_liquidity,
            "has_one_year_history": has_one_year_history,
            "dollar_volume_90d": dollar_volume,
            "return_252d": return_252d,
            "minimum_dollar_volume_90d": minimum_dollar_volume,
        }
        if not accepted and replacement_ticker:
            rejected.add(replacement_ticker)
        scored.append(item)
    return scored, rejected
