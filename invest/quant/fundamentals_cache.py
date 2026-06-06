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

import pickle
import time
from pathlib import Path
from typing import Any

import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential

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
    return CACHE_DIR / f"{ticker.upper().replace('/', '_')}.pkl"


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
        with open(path, "rb") as fh:
            data = pickle.load(fh)
        if isinstance(data, dict) and all(k in data for k in _FUND_KEYS):
            return data
    except Exception:
        return None
    return None


def store(ticker: str, fundamentals: dict[str, Any]) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _path(ticker).with_suffix(".pkl.tmp")
        with open(tmp, "wb") as fh:
            pickle.dump(fundamentals, fh, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(_path(ticker))
    except Exception:
        pass


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8), reraise=True)
def _fetch_history(ticker_obj: "yf.Ticker"):
    return ticker_obj.history(period="3y", auto_adjust=True, interval="1d").tz_localize(None)


def install_fundamentals_cache(core, ttl_days: float = DEFAULT_TTL_DAYS) -> None:
    """Patch core.fetch_ticker_data to serve fundamentals from disk when fresh."""
    if ttl_days <= 0 or getattr(core, "_fundamentals_cache_installed", False):
        return

    def cached_fetch_ticker_data(ticker_symbol: str):
        cached = load_cached(ticker_symbol, ttl_days)
        core._yf_throttle()
        ticker = yf.Ticker(ticker_symbol)
        history = _fetch_history(ticker)
        if cached is None:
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
