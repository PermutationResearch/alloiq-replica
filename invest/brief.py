from __future__ import annotations

from typing import Any


FLOW_MAJOR_MIN_VOLUME = 10_000_000
FLOW_PENNY_MAX_PRICE = 5

FLOW_ROW_FIELDS = {
    "symbol",
    "name",
    "signal",
    "signal_squeeze_metrics",
    "signal_legacy",
    "pct_bot",
    "pct_bot_legacy",
    "dpi_pct",
    "dix_dollar_pct",
    "buy_ratio",
    "buy_ratio_legacy",
    "buy_ratio_label",
    "buy_ratio_label_legacy",
    "bought_volume",
    "sold_volume",
    "total_volume",
    "flow_total_volume",
    "buy_pressure_score",
    "sell_pressure_score",
    "last_price",
    "flow_last_price",
    "price",
    "five_day_pct",
    "in_portfolio",
    "in_watchlist",
    "interpretation",
}


def build_brief_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build the tiny first-screen payload used by the dashboard brief."""
    benchmark = payload.get("portfolio_benchmark") or {}
    actions = benchmark.get("action_queue") or []
    horizons = benchmark.get("horizon_returns") or []
    benchmarks = benchmark.get("benchmarks") or []
    macro = payload.get("macro") or {}
    flow = payload.get("institutional_flow") or {}
    site = payload.get("site") or {}

    return {
        "status": "ok",
        "as_of": payload.get("as_of"),
        "session": payload.get("session"),
        "site": {
            "built_at": site.get("built_at"),
            "last_run_kind": site.get("last_run_kind"),
            "source_report": site.get("source_report"),
            "privacy": site.get("privacy"),
        },
        "macro": {
            "regime": macro.get("regime"),
            "scores": macro.get("scores") or {},
        },
        "decision_stack": {
            "lead_trade": actions[0] if actions else None,
            "action_count": len(actions),
            "active_trade_count": sum(
                1 for row in actions if abs(float(row.get("recommended_delta_weight") or 0)) >= 0.0005
            ),
            "horizon_returns": horizons[:5],
            "benchmarks": [
                row
                for row in benchmarks
                if row.get("name") in {"AI Thesis Core median proxy", "Tier 1 median proxy", "Nasdaq 100"}
            ][:4],
        },
        "flow_meter": build_flow_meter(flow),
    }


def build_flow_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a compact payload for the Flow and Flow Portfolio views."""
    flow = payload.get("institutional_flow") or {}
    market_wide = flow.get("market_wide") or {}
    watchlist = flow.get("watchlist") or {}
    by_symbol = flow.get("by_symbol") if isinstance(flow.get("by_symbol"), dict) else {}
    major_rows = _major_flow_rows(by_symbol)

    return {
        "status": "ok",
        "as_of": payload.get("as_of"),
        "session": payload.get("session"),
        "site": payload.get("site") or {},
        "institutional_flow": {
            "status": flow.get("status"),
            "source": flow.get("source"),
            "methodology_ref": flow.get("methodology_ref"),
            "methodology": flow.get("methodology"),
            "methodology_legacy": flow.get("methodology_legacy"),
            "period_days": flow.get("period_days"),
            "period_start": flow.get("period_start"),
            "period_end": flow.get("period_end"),
            "as_of": flow.get("as_of"),
            "default_signal_mode": flow.get("default_signal_mode"),
            "signal_modes": flow.get("signal_modes") or {},
            "thresholds": flow.get("thresholds") or {},
            "market_summary": flow.get("market_summary") or {},
            "watchlist": {
                "symbol_count": watchlist.get("symbol_count"),
                "most_bought": _slim_flow_rows(watchlist.get("most_bought") or []),
                "most_sold": _slim_flow_rows(watchlist.get("most_sold") or []),
            },
            "by_symbol": _slim_flow_by_symbol(major_rows),
            "market_wide": {
                "pool_size": market_wide.get("pool_size"),
                "most_bought": _slim_flow_rows(market_wide.get("most_bought") or []),
                "most_sold": _slim_flow_rows(market_wide.get("most_sold") or []),
                "top_dpi": _slim_flow_rows(market_wide.get("top_dpi") or []),
                "top_avg_buy_ratio": _slim_flow_rows(market_wide.get("top_avg_buy_ratio") or []),
            },
        },
        "flow_signal_portfolio": payload.get("flow_signal_portfolio") or {},
    }


def build_flow_meter(flow: dict[str, Any]) -> dict[str, Any]:
    market = flow.get("market_summary") or {}
    buy = float(market.get("investor_buying_proxy") or 0)
    sell = float(market.get("investor_selling_proxy") or 0)
    total = buy + sell
    dpi = _num(market.get("dpi_share_pct"), market.get("dix_like_ratio_pct"))
    raw_buy_pct = (buy / total) * 100 if total > 0 else (dpi if dpi is not None else 50.0)
    band = _band_pressure(flow)
    band_total = band["buy"]["total"] + band["sell"]["total"]
    band_buy_pct = (band["buy"]["total"] / band_total) * 100 if band_total > 0 else raw_buy_pct
    adjusted_buy_pct = (raw_buy_pct * 0.6) + (band_buy_pct * 0.4)
    net = float(market.get("net_buying_proxy") or buy - sell)
    return {
        "raw": {
            "signal": market.get("signal_squeeze_metrics") or market.get("signal") or _signal_label(raw_buy_pct),
            "buy_pct": round(raw_buy_pct, 1),
            "sell_pct": round(100 - raw_buy_pct, 1),
            "net": round(net, 2),
        },
        "band": {
            "buy_pct": round(band_buy_pct, 1),
            "buy_count": band["buy"]["count"],
            "buy_avg": band["buy"]["avg"],
            "buy_max": band["buy"]["max"],
            "sell_count": band["sell"]["count"],
            "sell_avg": band["sell"]["avg"],
            "sell_max": band["sell"]["max"],
        },
        "adjusted": {
            "signal": _signal_label(adjusted_buy_pct),
            "buy_pct": round(adjusted_buy_pct, 1),
            "sell_pct": round(100 - adjusted_buy_pct, 1),
        },
    }


def _band_pressure(flow: dict[str, Any]) -> dict[str, dict[str, float]]:
    rows = (flow.get("by_symbol") or {}).values() if isinstance(flow.get("by_symbol"), dict) else []
    stats = {
        "buy": {"count": 0, "total": 0.0, "avg": 0.0, "max": 0.0},
        "sell": {"count": 0, "total": 0.0, "avg": 0.0, "max": 0.0},
    }
    for row in rows:
        price = _num(row.get("last_price"))
        if price is not None and price < FLOW_PENNY_MAX_PRICE:
            continue
        volume = _num(row.get("flow_total_volume"), row.get("total_volume")) or 0.0
        if volume < FLOW_MAJOR_MIN_VOLUME and not row.get("in_portfolio"):
            continue
        sig = str(row.get("signal_squeeze_metrics") or row.get("signal") or "").lower()
        dpi = _num(row.get("dpi_pct"), row.get("pct_bot"))
        if dpi is None:
            continue
        if sig == "buy":
            strength = max(0.0, dpi - 45.0)
        elif sig == "sell":
            strength = max(0.0, 35.0 - dpi)
        else:
            continue
        side = stats[sig]
        side["count"] += 1
        side["total"] += strength
        side["max"] = max(side["max"], strength)
    for side in stats.values():
        side["total"] = round(side["total"], 1)
        side["avg"] = round(side["total"] / side["count"], 1) if side["count"] else 0.0
        side["max"] = round(side["max"], 1)
    return stats


def _slim_flow_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: row.get(key)
        for key in FLOW_ROW_FIELDS
        if isinstance(row, dict) and row.get(key) is not None
    }


def _slim_flow_rows(rows: list[dict[str, Any]], limit: int = 80) -> list[dict[str, Any]]:
    return [_slim_flow_row(row) for row in (rows or [])[:limit] if isinstance(row, dict)]


def _slim_flow_by_symbol(rows: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for sym, row in (rows or {}).items():
        if not isinstance(row, dict):
            continue
        symbol = str(sym or row.get("symbol") or "").upper().strip()
        if symbol:
            out[symbol] = _slim_flow_row({"symbol": symbol, **row})
    return out


def _major_flow_rows(rows: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for sym, row in (rows or {}).items():
        if not isinstance(row, dict):
            continue
        symbol = str(sym or row.get("symbol") or "").upper().strip()
        if not symbol:
            continue
        price = _num(row.get("last_price"), row.get("flow_last_price"), row.get("price"))
        if price is not None and price < FLOW_PENNY_MAX_PRICE:
            continue
        volume = _num(row.get("flow_total_volume"), row.get("total_volume")) or 0.0
        signal = str(row.get("signal_squeeze_metrics") or row.get("signal") or "").lower()
        major = volume >= FLOW_MAJOR_MIN_VOLUME or bool(row.get("in_portfolio")) or bool(row.get("in_watchlist"))
        if signal in {"buy", "sell"} and major:
            out[symbol] = row
    return out


def _num(*values: Any) -> float | None:
    for value in values:
        if value is None or value == "":
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        return number
    return None


def _signal_label(value: float) -> str:
    if value >= 55:
        return "Buy tilt"
    if value <= 45:
        return "Sell tilt"
    return "Mixed"
