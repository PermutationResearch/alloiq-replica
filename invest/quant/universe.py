"""Build the symbol universe for quant portfolio runs."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

import yaml

from invest.config import CONFIG_DIR

# Renamed / common fixes before yfinance (13F symbols are often stale)
QUANT_SYMBOL_ALIASES: dict[str, str] = {
    "SQ": "XYZ",  # Block, Inc.
}

# Preferred shares, warrants, units — yfinance often lacks fundamentals we need
_PREFERRED_RE = re.compile(r"^[A-Z0-9]{1,6}-P[A-Z]{0,2}$")
_WARRANT_RE = re.compile(r"^[A-Z0-9]{2,6}((WW|WT|WS)$|-(WT|WW|WS)$)")

from invest.thesis_buckets import AI_THESIS_BUCKETS  # canonical thesis bucket ids

DEFAULT_QUANT_MAX_TICKERS = 750


def normalize_quant_symbol(symbol: str | None) -> str | None:
    if not symbol:
        return None
    s = str(symbol).upper().strip().replace(".", "-")
    return QUANT_SYMBOL_ALIASES.get(s, s)


def is_quant_eligible_symbol(symbol: str | None) -> bool:
    """
    Skip 13F names that are not liquid common equity/ETF candidates for factor scoring.
    """
    s = normalize_quant_symbol(symbol)
    if not s or len(s) > 6:
        return False
    if _PREFERRED_RE.match(s) or _WARRANT_RE.match(s):
        return False
    if s.endswith("W") and len(s) >= 5 and not s.endswith("EW"):
        # Many warrants (TICAW, RVMDW); keep names like SCHW, DELL via length/heuristic
        if s.endswith(("AW", "WW", "TW", "RW", "LW", "DW", "MW")):
            return False
    return True


def _load_quant_theme_config() -> dict[str, Any]:
    path = CONFIG_DIR / "quant_theme_universe.yaml"
    if not path.exists():
        return {}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _theme_symbols_from_buckets() -> list[str]:
    path = CONFIG_DIR / "buckets.yaml"
    if not path.exists():
        return []
    with open(path) as f:
        data = yaml.safe_load(f) or {}
    buckets = data.get("symbol_buckets") or {}
    out: list[str] = []
    for sym, bucket in buckets.items():
        if bucket in AI_THESIS_BUCKETS:
            out.append(str(sym).upper().strip())
    return out


def theme_supplemental_symbols() -> list[str]:
    """Curated choke-point / datacenter-supply names beyond buckets.yaml."""
    cfg = _load_quant_theme_config()
    ordered: list[str] = []
    seen: set[str] = set()

    def add(sym: str | None) -> None:
        if not sym:
            return
        s = str(sym).upper().strip()
        if not s or s in seen:
            return
        seen.add(s)
        ordered.append(s)

    for sym in _theme_symbols_from_buckets():
        add(sym)

    for sym in cfg.get("datacenter_supply_chain") or []:
        add(sym)

    for key, symbols in cfg.items():
        if key in {"ai_thesis_buckets", "datacenter_supply_chain", "supplemental_by_bucket"}:
            continue
        if isinstance(symbols, list):
            for sym in symbols:
                add(sym)

    by_bucket = cfg.get("supplemental_by_bucket") or {}
    for bucket in AI_THESIS_BUCKETS:
        for sym in by_bucket.get(bucket) or []:
            add(sym)

    return ordered


def manager_symbols_from_payload(payload: dict) -> list[str]:
    """Every resolved symbol held by any stored manager filing."""
    radar = (payload.get("manager_radar") or {}) if payload else {}
    ordered: list[str] = []
    seen: set[str] = set()

    def add(sym: str | None) -> None:
        if not sym:
            return
        s = str(sym).upper().strip()
        if not s or s in seen:
            return
        seen.add(s)
        ordered.append(s)

    for mgr in radar.get("focus_managers") or []:
        for pos in (mgr.get("positions") or []) + (mgr.get("top_positions") or []):
            add(pos.get("symbol"))

    for sym in (radar.get("by_symbol") or {}).keys():
        add(sym)

    return ordered


def consensus_symbols_from_payload(payload: dict, limit: int | None = 500) -> list[str]:
    """Manager-consensus symbols ranked by how many managers hold the name."""
    by_symbol = (payload.get("manager_radar") or {}).get("by_symbol") or {}
    ranked: list[tuple[str, int]] = []
    for sym, row in by_symbol.items():
        if not sym:
            continue
        count = int(
            row.get("common_manager_count")
            or row.get("manager_count")
            or row.get("consensus_manager_count")
            or 0
        )
        ranked.append((str(sym).upper(), count))
    ranked.sort(key=lambda item: (-item[1], item[0]))
    syms = [sym for sym, _ in ranked]
    if limit is not None and limit > 0:
        return syms[:limit]
    return syms


def build_quant_universe(
    gw: dict[str, float],
    watchlist: Iterable[str],
    *,
    manager_symbols: Iterable[str] | None = None,
    consensus_symbols: Iterable[str] | None = None,
    max_tickers: int = DEFAULT_QUANT_MAX_TICKERS,
) -> list[str]:
    """
    Priority (never dropped when max_tickers allows):
      1. GW book
      2. All manager portfolio symbols
      3. AI thesis bucket + supplemental / datacenter supply chain
      4. Watchlist / consensus
      5. Quant research list (core.tickers) up to cap
    """
    from invest.quant import core as qcore

    mandatory: list[str] = []
    optional: list[str] = []
    seen_collect: set[str] = set()

    def add(target: list[str], sym: str | None) -> None:
        if not sym:
            return
        s = normalize_quant_symbol(sym)
        if not s or s in seen_collect:
            return
        if not is_quant_eligible_symbol(s):
            return
        seen_collect.add(s)
        target.append(s)

    for sym in sorted(gw.keys()):
        add(mandatory, sym)
    if manager_symbols:
        for sym in manager_symbols:
            add(mandatory, sym)
    for sym in theme_supplemental_symbols():
        add(mandatory, sym)

    for sym in watchlist or []:
        add(optional, sym)
    if consensus_symbols:
        for sym in consensus_symbols:
            add(optional, sym)
    for sym in qcore.tickers:
        add(optional, sym)

    result = list(mandatory)
    result_seen = set(result)
    cap = max_tickers if max_tickers and max_tickers > 0 else None
    for sym in optional:
        if cap is not None and len(result) >= cap:
            break
        if sym not in result_seen:
            result_seen.add(sym)
            result.append(sym)

    if cap is not None:
        # Mandatory set can exceed cap; keep all GW/manager/theme names.
        return result[: max(cap, len(mandatory))]
    return result
