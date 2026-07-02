"""On-disk cache for yfinance fundamentals (info / financials / balance sheet /
cashflow), which change quarterly but were being refetched every daily run.

`core.fetch_ticker_data` makes nine yfinance calls per ticker: price history
(daily — must stay fresh) plus six fundamental frames (quarterly — safe to
cache). On a cache hit this wrapper makes a single call (history) instead of
nine, which is the dominant cost of the 300+ ticker quant sweep.

Installed by monkeypatching ``core.fetch_ticker_data`` so we avoid editing the
large core module; ``process_single_ticker`` resolves the name from the core
namespace at call time, so the patched version is what runs.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential

from invest.io import atomic_write_json

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "fundamentals"
DEFAULT_TTL_DAYS = 7

_FUND_KEYS = (
    "info",
    "financials",
    "balance_sheet",
    "cashflow",
    "quarterly_financials",
    "quarterly_balance_sheet",
    "quarterly_cashflow",
)


def _path(ticker: str) -> Path:
    return CACHE_DIR / f"{ticker.upper().replace('/', '_')}.json"


def _encode_value(value: Any) -> Any:
    if isinstance(value, pd.DataFrame):
        return {
            "__thelma_type__": "dataframe",
            "value": json.loads(value.to_json(orient="split", date_format="iso")),
        }
    if isinstance(value, pd.Series):
        return {
            "__thelma_type__": "series",
            "value": json.loads(value.to_json(orient="split", date_format="iso")),
        }
    return value


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict) and value.get("__thelma_type__") == "dataframe":
        raw = value.get("value") or {}
        return pd.DataFrame(data=raw.get("data") or [], index=raw.get("index"), columns=raw.get("columns"))
    if isinstance(value, dict) and value.get("__thelma_type__") == "series":
        raw = value.get("value") or {}
        data = raw.get("data") or []
        return pd.Series(data=data, index=raw.get("index"), name=raw.get("name"))
    return value


def _encode_cache(fundamentals: dict[str, Any]) -> dict[str, Any]:
    return {key: _encode_value(fundamentals.get(key)) for key in _FUND_KEYS}


def _decode_cache(fundamentals: dict[str, Any]) -> dict[str, Any]:
    return {key: _decode_value(fundamentals.get(key)) for key in _FUND_KEYS}


def _is_fresh(path: Path, ttl_days: float) -> bool:
    if not path.exists():
        return False
    age_days = (time.time() - path.stat().st_mtime) / 86400.0
    return age_days < ttl_days


def load_cached(ticker: str, ttl_days: float) -> dict[str, Any] | None:
    path = _path(ticker)
    if not _is_fresh(path, ttl_days):
        return None
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict) and all(k in data for k in _FUND_KEYS):
            return _decode_cache(data)
    except Exception:
        return None
    return None


def store(ticker: str, fundamentals: dict[str, Any]) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        atomic_write_json(_path(ticker), _encode_cache(fundamentals), indent=2)
    except Exception:
        pass


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8), reraise=True)
def _fetch_history(ticker_obj: "yf.Ticker"):
    return ticker_obj.history(period="5y", auto_adjust=True, interval="1d").tz_localize(None)


def install_fundamentals_cache(core, ttl_days: float = DEFAULT_TTL_DAYS) -> None:
    """Patch core.fetch_ticker_data to serve fundamentals from disk when fresh."""
    if ttl_days <= 0 or getattr(core, "_fundamentals_cache_installed", False):
        return

    def cached_fetch_ticker_data(ticker_symbol: str):
        cached = load_cached(ticker_symbol, ttl_days)
        ticker = yf.Ticker(ticker_symbol)
        history = pd.DataFrame()
        cached_history = getattr(core, "_cached_ticker_history", None)
        if callable(cached_history):
            try:
                history = cached_history(ticker_symbol)
            except Exception:
                history = pd.DataFrame()
        if history.empty:
            core._yf_throttle()
            history = _fetch_history(ticker)
        if cached is None:
            core._yf_throttle()
            cached = {
                "info": ticker.info,
                "financials": ticker.financials,
                "balance_sheet": ticker.balance_sheet,
                "cashflow": ticker.cashflow,
                "quarterly_financials": ticker.quarterly_financials,
                "quarterly_balance_sheet": ticker.quarterly_balance_sheet,
                "quarterly_cashflow": ticker.quarterly_cashflow,
            }
            store(ticker_symbol, cached)
        return (
            ticker,
            history,
            cached["info"],
            cached["financials"],
            cached["balance_sheet"],
            cached["cashflow"],
            cached["quarterly_financials"],
            cached["quarterly_balance_sheet"],
            cached["quarterly_cashflow"],
        )

    core._fetch_ticker_data_original = core.fetch_ticker_data
    core.fetch_ticker_data = cached_fetch_ticker_data
    core._fundamentals_cache_installed = True
