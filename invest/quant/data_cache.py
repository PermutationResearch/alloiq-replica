"""Run-scoped price panel cache (one yfinance sweep per quant snapshot)."""
from __future__ import annotations

from typing import Any

_ETF_HISTORIES: dict[str, Any] | None = None
_CACHE_KEY: tuple[str, ...] | None = None


def get_etf_histories(qa: Any, etf_list: tuple[str, ...] | list[str]) -> dict[str, Any]:
    """Fetch ETF histories once per process run for a given symbol set."""
    global _ETF_HISTORIES, _CACHE_KEY
    key = tuple(sorted(str(s) for s in etf_list))
    if _ETF_HISTORIES is not None and _CACHE_KEY == key:
        return _ETF_HISTORIES
    _ETF_HISTORIES = qa.fetch_all_etf_histories(key)
    _CACHE_KEY = key
    return _ETF_HISTORIES


def clear_run_cache() -> None:
    global _ETF_HISTORIES, _CACHE_KEY
    _ETF_HISTORIES = None
    _CACHE_KEY = None
