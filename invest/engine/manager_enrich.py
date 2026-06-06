from __future__ import annotations

from collections import defaultdict
import math
from typing import Any

from invest.engine.scoring import SymbolScore

GROUP_META: dict[str, dict[str, str]] = {
    "Tier 1 Watch": {
        "key": "tier_1",
        "description": "Situational Awareness / Leopold, Altimeter, Dragoneer, and D1.",
    },
    "Manager Context Bench": {
        "key": "tier_2",
        "description": "Established allocator context for sizing, crowding, and benchmark checks.",
    },
    "Focus Managers": {
        "key": "focus",
        "description": "Tracked 13F managers in the public radar.",
    },
}

LENS_BY_KEY: dict[str, str] = {
    "situational-awareness": "AI-max public equity specialist",
    "altimeter": "Growth and AI infrastructure allocator",
    "dragoneer": "Late-stage growth and public crossover",
    "d1-capital": "Concentrated growth and technology",
}


def watchlist_symbols(gw: dict[str, float], scores: list[SymbolScore], limit: int = 45) -> set[str]:
    symbols = set(gw.keys())
    for score in sorted(
        (s for s in scores if s.symbol not in symbols and s.manager_count > 0),
        key=lambda s: -s.score,
    ):
        if len(symbols) >= limit:
            break
        symbols.add(score.symbol)
    return symbols


def _weighted_pct(positions: list[dict], predicate) -> float:
    total = sum(float(p.get("fund_weight") or 0) for p in positions)
    if total <= 0:
        return 0.0
    covered = sum(float(p.get("fund_weight") or 0) for p in positions if predicate(p))
    return round(covered / total * 100.0, 2)


def _normalize_report_price(price: float | None, current: float | None) -> float | None:
    if price is None or not math.isfinite(price) or price <= 0:
        return None
    if _finite_positive(current) and price > current * 25:
        scaled = price / 1000.0
        if scaled <= current * 25:
            return round(scaled, 4)
    return round(price, 4)


def _finite_positive(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(float(value)) and float(value) > 0


def enrich_position(position: dict, prices: dict[str, dict]) -> dict:
    sym = position.get("symbol")
    px = prices.get(sym or "", {})
    current = px.get("last_price")
    report_price = _normalize_report_price(position.get("latest_report_price"), current)
    if report_price is not None:
        position["latest_report_price"] = report_price
    reported = position.get("reported_amount")
    fund_weight = float(position.get("fund_weight") or 0)
    implied_total = reported / fund_weight if isinstance(reported, (int, float)) and fund_weight > 0 else None
    if isinstance(reported, (int, float)) and (
        reported > 1_000_000_000_000
        or (implied_total is not None and implied_total > 500_000_000_000)
    ):
        position["reported_amount"] = reported / 1000.0
        reported = position["reported_amount"]
    if _finite_positive(current):
        current = float(current)
        position["current_price"] = current
        if report_price and report_price > 0:
            position["value_change_since_report_pct"] = round((current / report_price - 1.0) * 100.0, 2)
            if reported:
                position["current_value_estimate"] = round(reported * (current / report_price), 4)
            position["entry_price_estimate"] = report_price
            position["entry_return_estimate_pct"] = position["value_change_since_report_pct"]
            position["valuation_method"] = "observed_13f_share_delta_weighted_average"
            position["valuation_confidence"] = "medium"
            position["source"] = "public_13f_plus_latest_daily_close"
    return position


def enrich_manager_payload(
    manager: dict,
    *,
    gw: dict[str, float],
    watchlist: set[str],
    prices: dict[str, dict],
) -> dict:
    positions = [enrich_position(dict(p), prices) for p in manager.get("positions") or []]
    manager["positions"] = positions
    manager["top_positions"] = positions[:10]
    manager["resolved_position_count"] = sum(1 for p in positions if p.get("symbol"))
    manager["status"] = "ok"
    manager["lens"] = LENS_BY_KEY.get(manager.get("manager_key", ""), "AI-market public-equity signal.")
    manager["symbol_coverage_pct"] = _weighted_pct(positions, lambda p: bool(p.get("symbol")))
    manager["default_portfolio_overlap_pct"] = _weighted_pct(
        positions, lambda p: bool(p.get("symbol")) and p["symbol"] in gw
    )
    manager["thelma_watchlist_pct"] = _weighted_pct(
        positions, lambda p: bool(p.get("symbol")) and p["symbol"] in watchlist
    )
    top10 = sorted(positions, key=lambda p: float(p.get("fund_weight") or 0), reverse=True)[:10]
    manager["top10_concentration_pct"] = round(
        sum(float(p.get("fund_weight") or 0) for p in top10) * 100.0, 2
    )
    manager["bucket_classified_pct"] = _weighted_pct(
        positions, lambda p: bool(p.get("bucket")) and p.get("bucket") != "unmapped"
    )
    return manager


def build_focus_manager_groups(managers: list[dict]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for manager in managers:
        grouped[manager.get("manager_group") or "Focus Managers"].append(manager)
    groups: list[dict[str, Any]] = []
    for label, rows in grouped.items():
        meta = GROUP_META.get(label, {"key": label.lower().replace(" ", "_"), "description": ""})
        groups.append(
            {
                "key": meta["key"],
                "label": label,
                "description": meta["description"],
                "managers": sorted(rows, key=lambda m: m.get("manager_name") or ""),
            }
        )
    order = {"tier_1": 0, "tier_2": 1, "focus": 2}
    groups.sort(key=lambda g: order.get(g["key"], 99))
    return groups
