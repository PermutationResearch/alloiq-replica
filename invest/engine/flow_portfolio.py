from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from invest.config import bucket_for
from invest.finra_flow import DEFAULT_FLOW_SIGNAL_MODE, FlowSignalMode, resolve_flow_signal
from invest.engine.benchmark import weighted_portfolio_return
from invest.engine.consensus import SymbolConsensus
from invest.engine.scoring import SymbolScore
from invest.engine.sizing import TradeAction

DEFAULT_FLOW_LIMITS = {
    "max_single_name_weight": 0.15,
    "max_bucket_weight": 0.45,
    "min_signal_family_count": 2,
}


def _flow_limits(risk: dict[str, Any] | None) -> dict[str, Any]:
    limits = (risk or {}).get("limits") or {}
    return {
        "max_single_name_weight": float(
            limits.get("max_single_name_weight", DEFAULT_FLOW_LIMITS["max_single_name_weight"])
        ),
        "max_bucket_weight": float(
            limits.get("max_bucket_weight", DEFAULT_FLOW_LIMITS["max_bucket_weight"])
        ),
        "min_signal_family_count": int(
            limits.get("min_signal_family_count", DEFAULT_FLOW_LIMITS["min_signal_family_count"])
        ),
        "max_daily_turnover": float(limits.get("max_daily_turnover", 0.08)),
        "max_one_ticket_delta": float(limits.get("max_one_ticket_delta", 0.03)),
    }


def _apply_flow_sleeve_governance(
    rows: list[dict[str, Any]],
    limits: dict[str, Any],
) -> dict[str, Any]:
    """Apply Trade OS-style sleeve caps (study weights, not execution tickets)."""
    max_name = float(limits["max_single_name_weight"])
    max_bucket = float(limits["max_bucket_weight"])
    single_capped: list[str] = []
    bucket_capped: list[str] = []

    for row in rows:
        weight = float(row.get("proposed_weight") or 0)
        if weight > max_name:
            single_capped.append(str(row["symbol"]))
            row["proposed_weight"] = round(max_name, 6)

    by_bucket: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_bucket.setdefault(bucket_for(str(row.get("symbol") or "")), []).append(row)
    for bucket, items in by_bucket.items():
        bucket_total = sum(float(r.get("proposed_weight") or 0) for r in items)
        if bucket_total > max_bucket:
            scale = max_bucket / bucket_total
            bucket_capped.append(bucket)
            for row in items:
                row["proposed_weight"] = round(float(row.get("proposed_weight") or 0) * scale, 6)

    total = sum(float(r.get("proposed_weight") or 0) for r in rows) or 1.0
    for row in rows:
        row["proposed_weight"] = round(float(row.get("proposed_weight") or 0) / total, 6)
        row["proposed_weight_pct"] = round(row["proposed_weight"] * 100.0, 2)

    return {
        "max_single_name_weight_pct": round(max_name * 100.0, 2),
        "max_bucket_weight_pct": round(max_bucket * 100.0, 2),
        "min_signal_family_count": int(limits["min_signal_family_count"]),
        "max_daily_turnover_pct": round(float(limits.get("max_daily_turnover", 0.08)) * 100.0, 2),
        "max_one_ticket_delta_pct": round(float(limits.get("max_one_ticket_delta", 0.03)) * 100.0, 2),
        "single_name_capped_symbols": single_capped,
        "bucket_capped_buckets": bucket_capped,
        "note": (
            "Flow sleeve uses the same concentration limits as Trade OS (risk.yaml). "
            "Weights are study-only; live execution remains manual."
        ),
    }


@dataclass
class FlowSignalCandidate:
    symbol: str
    score: float
    score_components: dict[str, float]
    signal_families: list[str]
    signal_family_count: int
    manager_count: int
    flow_signal: str
    flow_signal_squeeze_metrics: str
    flow_signal_legacy: str
    flow_buy_ratio: float | None
    flow_pct_bot: float | None
    flow_total_volume: int
    portfolio_weight: float
    trade_action: str
    action_rationale: str
    trigger: str
    risk: str
    falsifier: str
    peer_avg_weight: float = 0.0
    five_day_pct: float | None = None
    flow_bought_volume: int = 0
    flow_buy_pressure_score: float = 0.0


def _gw_posture(gw_weight: float, proposed_weight: float, peer_avg_weight: float) -> str:
    if gw_weight <= 0:
        return "white_space"
    if proposed_weight > gw_weight * 1.15:
        return "flow_overweight_vs_gw"
    if gw_weight > max(peer_avg_weight, 0.01) * 1.05 and proposed_weight < gw_weight * 0.85:
        return "underweight_vs_gw"
    if proposed_weight < gw_weight * 0.85:
        return "underweight_vs_gw"
    return "aligned"


def _gw_posture_label(posture: str) -> str:
    return {
        "white_space": "White space (not in GW)",
        "flow_overweight_vs_gw": "Flow sleeve > GW weight",
        "underweight_vs_gw": "Flow sleeve < GW weight",
        "aligned": "Aligned with GW",
    }.get(posture, posture)


def _flow_tilt_multiplier(flow_signal: str, mode: FlowSignalMode | str | None = None) -> float:
    """Study tilt from TRF band (not execution sizing)."""
    signal = (flow_signal or "Neutral").strip().title()
    mode_key = (mode or DEFAULT_FLOW_SIGNAL_MODE).strip().lower()
    if mode_key == "legacy":
        if signal == "Buy":
            return 1.25
        if signal == "Sell":
            return 0.60
        return 0.90
    if signal == "Buy":
        return 1.10
    if signal == "Sell":
        return 0.90
    return 1.0


def _flow_impact_label(flow_signal: str, tilt: float, mode: FlowSignalMode | str | None = None) -> str:
    signal = (flow_signal or "Neutral").strip().title()
    mode_key = (mode or DEFAULT_FLOW_SIGNAL_MODE).strip().lower()
    if mode_key == "legacy":
        if signal == "Buy":
            return f"Legacy buy band — sleeve boost (×{tilt:.2f})"
        if signal == "Sell":
            return f"Legacy sell band — sleeve trim (×{tilt:.2f})"
        return f"Legacy neutral — slight trim (×{tilt:.2f})"
    if signal == "Buy":
        return f"DPI ≥45% band — mild sleeve boost (×{tilt:.2f})"
    if signal == "Sell":
        return f"DPI <35% band — mild sleeve trim (×{tilt:.2f})"
    return f"Neutral DPI band — no flow tilt (×{tilt:.2f})"


def _symbol_return(prices: dict[str, dict], symbol: str, horizon: str) -> float | None:
    px = prices.get(symbol, {}) or {}
    rets = px.get("returns") or {}
    val = rets.get(horizon)
    if val is None and horizon == "5d":
        val = px.get("five_day_pct")
    return float(val) if isinstance(val, (int, float)) else None


def _has_return_horizons(prices: dict[str, dict], symbol: str) -> bool:
    return (
        _symbol_return(prices, symbol, "1m") is not None
        and _symbol_return(prices, symbol, "3m") is not None
    )


def _top_up_prices_for_symbols(
    prices: dict[str, dict] | None,
    symbols: list[str],
) -> dict[str, dict]:
    """Fetch missing 1M/3M return proxies for flow candidates (never fail the whole block)."""
    merged = dict(prices or {})
    missing = sorted(
        {
            str(sym).upper().strip()
            for sym in symbols
            if sym and not _has_return_horizons(merged, str(sym).upper().strip())
        }
    )
    if not missing:
        return merged
    from invest.prices import fetch_prices

    merged.update(fetch_prices(missing))
    return merged


def _enrich_score_from_market(
    score: SymbolScore,
    flow_row: dict[str, Any] | None,
    prices: dict[str, dict] | None,
) -> SymbolScore:
    """Use price snapshot + TRF row so flow-only names get five-day context."""
    px = (prices or {}).get(score.symbol, {}) or {}
    five = score.five_day_pct
    if five is None:
        five = px.get("five_day_pct")
    if five is None and flow_row:
        raw = flow_row.get("five_day_pct")
        five = float(raw) if isinstance(raw, (int, float)) else None
    last = score.last_price
    if last is None:
        last = px.get("last_price")
    if last is None and flow_row:
        raw = flow_row.get("last_price")
        last = float(raw) if isinstance(raw, (int, float)) else None
    if five == score.five_day_pct and last == score.last_price:
        return score
    return replace(score, five_day_pct=five, last_price=last)


def _build_flow_pressure_summary(
    rows: list[dict[str, Any]],
    prices: dict[str, dict],
) -> dict[str, Any]:
    """How buy- vs sell-leaning names shape the flow sleeve and trailing returns."""
    total_vol = sum(int(r.get("flow_total_volume") or 0) for r in rows) or 1
    buy_rows = [r for r in rows if str(r.get("flow_signal") or "").lower() == "buy"]
    sell_rows = [r for r in rows if str(r.get("flow_signal") or "").lower() == "sell"]
    neutral_rows = [r for r in rows if str(r.get("flow_signal") or "").lower() not in {"buy", "sell"}]

    def _sleeve_stats(subset: list[dict[str, Any]]) -> dict[str, Any]:
        if not subset:
            return {
                "count": 0,
                "sleeve_weight_pct": 0.0,
                "volume_share_pct": 0.0,
                "return_1m": None,
                "return_3m": None,
            }
        w_raw = sum(float(r.get("proposed_weight") or 0) for r in subset)
        vol = sum(int(r.get("flow_total_volume") or 0) for r in subset)
        weights = {str(r["symbol"]).upper(): float(r["proposed_weight"]) for r in subset}
        total_w = sum(weights.values()) or 1.0
        weights = {k: v / total_w for k, v in weights.items()}
        r1, _ = weighted_portfolio_return(weights, prices, "1m")
        r3, _ = weighted_portfolio_return(weights, prices, "3m")
        return {
            "count": len(subset),
            "sleeve_weight_pct": round(w_raw * 100.0, 2),
            "volume_share_pct": round(vol / total_vol * 100.0, 2),
            "return_1m": round(r1, 2) if r1 is not None else None,
            "return_3m": round(r3, 2) if r3 is not None else None,
        }

    buy_stats = _sleeve_stats(buy_rows)
    sell_stats = _sleeve_stats(sell_rows)
    neutral_stats = _sleeve_stats(neutral_rows)

    horizon_impact: list[dict[str, Any]] = []
    for key, label in (("1m", "1M"), ("3m", "3M")):
        buy_ret = buy_stats["return_1m"] if key == "1m" else buy_stats["return_3m"]
        sell_ret = sell_stats["return_1m"] if key == "1m" else sell_stats["return_3m"]
        spread = (
            round(buy_ret - sell_ret, 2)
            if buy_ret is not None and sell_ret is not None
            else None
        )
        horizon_impact.append(
            {
                "key": key,
                "label": label,
                "buy_sleeve_return": buy_ret,
                "sell_sleeve_return": sell_ret,
                "buy_minus_sell_spread": spread,
            }
        )

    return {
        "buy_count": buy_stats["count"],
        "sell_count": sell_stats["count"],
        "neutral_count": neutral_stats["count"],
        "buy_sleeve_weight_pct": buy_stats["sleeve_weight_pct"],
        "sell_sleeve_weight_pct": sell_stats["sleeve_weight_pct"],
        "buy_volume_share_pct": buy_stats["volume_share_pct"],
        "sell_volume_share_pct": sell_stats["volume_share_pct"],
        "interpretation": (
            "Buy-leaning names receive a higher score share in the flow sleeve; sell-leaning names are "
            "down-weighted. Sub-sleeve returns show how each flow camp would have performed over 1M/3M "
            "if held at current tilted weights (proxy, not a live backtest)."
        ),
        "horizons": horizon_impact,
        "buy_leaders": sorted(
            buy_rows,
            key=lambda r: (-(r.get("flow_buy_ratio") or 0), -(r.get("flow_total_volume") or 0)),
        )[:5],
        "sell_leaders": sorted(
            sell_rows,
            key=lambda r: (r.get("flow_buy_ratio") or 999, -(r.get("flow_total_volume") or 0)),
        )[:5],
    }


def _build_performance_vs_gw(
    rows: list[dict[str, Any]],
    gw: dict[str, float],
    prices: dict[str, dict],
) -> dict[str, Any]:
    """Trailing return proxy: today's flow sleeve vs today's GW weights on same price windows."""
    flow_weights = {str(r["symbol"]).upper(): float(r["proposed_weight"]) for r in rows if r.get("symbol")}
    horizon_rows: list[dict[str, Any]] = []
    for key, label in (("1m", "1M"), ("3m", "3M")):
        flow_ret, flow_cov = weighted_portfolio_return(flow_weights, prices, key)
        gw_ret, gw_cov = weighted_portfolio_return(gw, prices, key)
        active = (
            round(flow_ret - gw_ret, 2)
            if flow_ret is not None and gw_ret is not None
            else None
        )
        horizon_rows.append(
            {
                "key": key,
                "label": label,
                "flow_return": round(flow_ret, 2) if flow_ret is not None else None,
                "gw_return": round(gw_ret, 2) if gw_ret is not None else None,
                "active_return": active,
                "flow_price_coverage_pct": round(flow_cov, 2),
                "gw_price_coverage_pct": round(gw_cov, 2),
            }
        )
    return {
        "basis": "current_composition_current_weight_proxy",
        "disclaimer": (
            "Applies today's score-weighted flow sleeve and today's GW weights to each symbol's "
            "trailing 1M/3M price window. This is not a historical rebalance backtest (composition "
            "is held fixed at the current snapshot)."
        ),
        "horizons": horizon_rows,
    }


def _build_gw_comparison_summary(
    rows: list[dict[str, Any]],
    gw: dict[str, float],
) -> dict[str, Any]:
    gw_syms = {s.upper() for s in gw}
    flow_syms = {str(r.get("symbol") or "").upper() for r in rows}
    overlap = gw_syms & flow_syms
    gw_total = sum(gw.values()) or 1.0
    overlap_gw_weight = sum(gw.get(s, 0.0) for s in overlap)
    gw_only = sorted(
        ((sym, gw[sym]) for sym in gw if sym not in flow_syms),
        key=lambda item: -item[1],
    )[:10]
    return {
        "portfolio_name": "Geoffrey Woo Portfolio",
        "gw_position_count": len(gw),
        "flow_position_count": len(rows),
        "overlap_count": len(overlap),
        "white_space_count": sum(1 for r in rows if float(r.get("gw_weight") or 0) <= 0),
        "gw_only_count": len(gw) - len(overlap),
        "overlap_gw_weight_pct": round(overlap_gw_weight / gw_total * 100.0, 2),
        "flow_sleeve_weight_pct": 100.0,
        "gw_only_top": [
            {"symbol": sym, "gw_weight": round(w, 6), "gw_weight_pct": round(w / gw_total * 100.0, 2)}
            for sym, w in gw_only
        ],
    }


def flow_universe_symbols(institutional_flow: dict[str, Any]) -> list[str]:
    """Symbols with FINRA TRF stats — same universe as the flow portfolio builder."""
    by_symbol, _ = _flow_maps(institutional_flow or {})
    return sorted(by_symbol.keys())


def watchlist_flow_symbols(institutional_flow: dict[str, Any]) -> list[str]:
    """GW/watchlist flow leaders only (excludes broad CNMS market-wide noise)."""
    watch = (institutional_flow or {}).get("watchlist") or {}
    out: list[str] = []
    seen: set[str] = set()
    for key in ("most_bought", "most_sold"):
        for row in watch.get(key) or []:
            if not isinstance(row, dict):
                continue
            sym = str(row.get("symbol") or "").upper().strip()
            if sym and sym not in seen:
                seen.add(sym)
                out.append(sym)
    return out


def _ordered_flow_symbols(
    institutional_flow: dict[str, Any],
    gw: dict[str, float],
) -> list[tuple[str, dict[str, Any]]]:
    """Watchlist + GW flow names first, then broader market-wide flow."""
    flow_by_symbol, _ = _flow_maps(institutional_flow or {})
    watch = (institutional_flow or {}).get("watchlist") or {}
    priority: list[str] = []
    seen: set[str] = set()
    for key in ("most_bought", "most_sold"):
        for row in watch.get(key) or []:
            sym = str((row or {}).get("symbol") or "").upper().strip()
            if sym and sym not in seen:
                seen.add(sym)
                priority.append(sym)
    for sym in sorted(gw.keys(), key=lambda s: -float(gw.get(s, 0.0))):
        u = str(sym).upper()
        if u not in seen:
            seen.add(u)
            priority.append(u)
    ordered = [(sym, flow_by_symbol[sym]) for sym in priority if sym in flow_by_symbol]
    def _flow_universe_rank(item: tuple[str, dict[str, Any]]) -> tuple:
        sym, row = item
        signal = str(row.get("signal") or "").lower()
        if signal == "buy":
            return (0, -(float(row.get("buy_pressure_score") or 0)), -int(row.get("bought_volume") or 0), sym)
        if signal == "sell":
            return (1, -(float(row.get("sell_pressure_score") or 0)), -int(row.get("sold_volume") or 0), sym)
        return (2, -int(row.get("total_volume") or 0), sym)

    rest = sorted(
        ((sym, row) for sym, row in flow_by_symbol.items() if sym not in seen),
        key=_flow_universe_rank,
    )
    return ordered + rest


def _resolve_flow_score(
    sym: str,
    scores_by_symbol: dict[str, SymbolScore],
    consensus: dict[str, SymbolConsensus],
    gw: dict[str, float],
) -> SymbolScore | None:
    score = scores_by_symbol.get(sym)
    if score:
        return score
    row = consensus.get(sym)
    if not row and sym not in gw:
        return None
    return SymbolScore(
        symbol=sym,
        bucket=row.bucket if row else bucket_for(sym),
        score=0.0,
        score_components={},
        signal_families=[],
        signal_family_count=0,
        manager_count=row.common_manager_count if row else 0,
        portfolio_weight=float(gw.get(sym, 0.0)),
        peer_avg_weight=row.peer_avg_weight if row else 0.0,
        five_day_pct=None,
        last_price=None,
        put_heavy=row.put_heavy if row else False,
        news_count=0,
        important_news_count=0,
        event_types=[],
        event_score=0.0,
    )


def _flow_promotion_eligible(
    candidate: FlowSignalCandidate,
    sym: str,
    directional_flow: dict[str, dict[str, Any]],
    gw: dict[str, float],
    *,
    min_flow_score: float = 10.0,
    limits: dict[str, Any] | None = None,
) -> bool:
    """Promote on flow+signals score with Trade OS min signal-family count."""
    if candidate.score < min_flow_score:
        return False
    if candidate.portfolio_weight > 0:
        return True
    min_families = int((limits or DEFAULT_FLOW_LIMITS)["min_signal_family_count"])
    if candidate.signal_family_count < min_families:
        return False
    if sym in gw or sym in directional_flow:
        return True
    return candidate.manager_count >= 2 and candidate.score >= 14.0


def _passes_white_space_gate(
    candidate: FlowSignalCandidate,
    sym: str,
    directional_flow: dict[str, dict[str, Any]],
    gw: dict[str, float],
    *,
    min_flow_score: float = 10.0,
    limits: dict[str, Any] | None = None,
) -> bool:
    return _flow_promotion_eligible(
        candidate,
        sym,
        directional_flow,
        gw,
        min_flow_score=min_flow_score,
        limits=limits,
    )


def preview_flow_candidate_symbols(
    *,
    scores: list[SymbolScore],
    actions: list[TradeAction],
    consensus: dict[str, SymbolConsensus],
    institutional_flow: dict[str, Any],
    gw: dict[str, float] | None = None,
    limit: int = 20,
) -> list[str]:
    """Rank likely flow-portfolio names before Alpha Vantage fetch."""
    gw = {str(k).upper(): float(v) for k, v in (gw or {}).items() if k}
    flow_by_symbol, directional_flow = _flow_maps(institutional_flow or {})
    action_by_symbol = {a.symbol: a for a in actions}
    scores_by_symbol = {s.symbol: s for s in scores}
    candidates: list[FlowSignalCandidate] = []

    for sym, flow_row in _ordered_flow_symbols(institutional_flow, gw):
        if not (
            flow_row.get("buy_ratio") is not None
            or flow_row.get("pct_bot") is not None
            or int(flow_row.get("total_volume") or 0) > 0
        ):
            continue
        score = _resolve_flow_score(sym, scores_by_symbol, consensus, gw)
        if not score:
            continue
        if score.manager_count < 1 and sym not in directional_flow and sym not in gw:
            continue
        candidate = _score_from_flow_and_signals(
            score=score,
            flow_row=flow_row,
            consensus_row=consensus.get(sym),
            action_by_symbol=action_by_symbol,
        )
        if _passes_white_space_gate(candidate, sym, directional_flow, gw):
            candidates.append(candidate)

    candidates.sort(key=lambda c: (-c.score, -c.signal_family_count, -c.manager_count, c.symbol))
    return [c.symbol for c in candidates[:limit]]


def _flow_maps(institutional_flow: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    watch = institutional_flow.get("watchlist") or {}
    market = institutional_flow.get("market_wide") or {}
    by_symbol: dict[str, dict[str, Any]] = {}

    for src in (
        institutional_flow.get("by_symbol"),
        watch.get("by_symbol"),
    ):
        if isinstance(src, dict):
            for sym, row in src.items():
                s = str(sym).upper().strip()
                if s and isinstance(row, dict):
                    by_symbol[s] = row

    rows = [
        *(watch.get("most_bought") or []),
        *(watch.get("most_sold") or []),
        *(market.get("most_bought") or []),
        *(market.get("most_sold") or []),
        *(market.get("top_dpi") or []),
        *(market.get("top_avg_buy_ratio") or []),
    ]
    thematic = institutional_flow.get("thematic") or {}
    if isinstance(thematic, dict):
        for block in thematic.values():
            if isinstance(block, dict):
                rows.extend(block.get("most_bought") or [])
                rows.extend(block.get("most_sold") or [])

    for row in rows:
        sym = str(row.get("symbol") or "").upper().strip()
        if not sym:
            continue
        current = by_symbol.get(sym)
        if current is None or (row.get("total_volume") or 0) > (current.get("total_volume") or 0):
            by_symbol[sym] = row
    return by_symbol, {s: r for s, r in by_symbol.items() if (r.get("signal") or "").lower() in {"buy", "sell"}}


def flow_lookup_map(
    institutional_flow: dict[str, Any] | None,
    extra_symbols: list[str] | None = None,
    prices: dict[str, dict] | None = None,
) -> dict[str, dict[str, Any]]:
    """Per-symbol FINRA map for leaderboards, GW watchlist, and on-demand supplements (e.g. quant top-IR)."""
    from invest.finra_flow import supplement_flow_symbols

    by_symbol, _ = _flow_maps(institutional_flow or {})
    out = dict(by_symbol)
    if extra_symbols and (institutional_flow or {}).get("status") == "ok":
        missing = [
            str(s).upper().strip()
            for s in extra_symbols
            if str(s).upper().strip() and str(s).upper().strip() not in out
        ]
        if missing:
            out.update(supplement_flow_symbols(missing, institutional_flow or {}, prices))
    return out


def _score_from_flow_and_signals(
    score: SymbolScore,
    flow_row: dict[str, Any] | None,
    consensus_row: SymbolConsensus | None,
    action_by_symbol: dict[str, TradeAction],
) -> FlowSignalCandidate:
    manager_max = 25.0
    catalyst_max = 20.0
    fit_max = 12.0
    px_max = 10.0
    opt_max = 5.0

    c = consensus_row
    flow_signal_sm = resolve_flow_signal(flow_row, "squeeze_metrics")
    flow_signal_legacy = resolve_flow_signal(flow_row, "legacy")
    flow_signal = flow_signal_sm
    flow_buy_ratio = (flow_row or {}).get("buy_ratio")
    flow_pct_bot = (flow_row or {}).get("dpi_pct") or (flow_row or {}).get("pct_bot")
    flow_dpi_pct = flow_pct_bot
    flow_total_volume = int((flow_row or {}).get("total_volume") or 0)
    flow_bought_volume = int((flow_row or {}).get("bought_volume") or 0)
    flow_buy_pressure_score = float((flow_row or {}).get("buy_pressure_score") or 0.0)

    manager_pts = min(manager_max, score.manager_count * 2.0 + (c.tier1_avg_weight * 45 if c else 0.0))
    if flow_signal == "Buy":
        manager_pts = min(manager_max, manager_pts + 2.0)
        if flow_buy_pressure_score > 0:
            # Scale ~0–3 pts from log10(buy_pressure); favors real buy-side size, not ratio alone.
            pressure_bonus = min(3.0, math.log10(max(flow_buy_pressure_score, 1.0)))
            manager_pts = min(manager_max, manager_pts + pressure_bonus)

    catalyst_pts = min(catalyst_max, len(score.event_types) * 5 + min(score.news_count, 12) * 0.5)
    if isinstance(flow_dpi_pct, (int, float)):
        if flow_dpi_pct >= 45.0:
            catalyst_pts = min(catalyst_max, catalyst_pts + 2.0)
        elif flow_dpi_pct < 35.0:
            catalyst_pts = min(catalyst_max, catalyst_pts + 1.0)

    fit_pts = 0.0
    if score.portfolio_weight > 0:
        fit_pts = fit_max
    elif score.manager_count >= 3:
        fit_pts = min(fit_max, 6.0 + score.manager_count * 1.2)

    px_pts = 0.0
    if score.five_day_pct is not None:
        if -8 <= score.five_day_pct <= 12:
            px_pts = min(px_max, abs(score.five_day_pct) * 0.8)
        elif score.five_day_pct < -8:
            px_pts = px_max * 0.3
        else:
            px_pts = px_max * 0.5
    if flow_signal == "Buy" and (score.five_day_pct is None or score.five_day_pct > -10):
        px_pts = min(px_max, px_pts + 1.0)

    opt_pts = 0.0
    if c and c.call_value > c.put_value:
        opt_pts = opt_max
    elif score.put_heavy:
        opt_pts = -opt_max

    components = {
        "manager": round(manager_pts, 2),
        "catalyst": round(catalyst_pts, 2),
        "portfolio_fit": round(fit_pts, 2),
        "price_action": round(px_pts, 2),
        "option_tilt": round(opt_pts, 2),
    }
    families = [k for k, v in components.items() if v >= 3]

    action = action_by_symbol.get(score.symbol)
    trade_action = action.trade_action if action else "study"
    rationale = action.rationale if action else "Flow + multi-family signals support review."
    trigger = "Recheck flow persistence and catalyst path before any sizing change."
    risk = "Flow proxies can reverse quickly; confirm with manager/news persistence."
    falsifier = "Buy-side flow weakens while catalysts decay or risk flags increase."
    if score.put_heavy:
        trigger = "Owned with risk flags: re-underwrite before adding."
        risk = "Put-heavy filings and adverse catalyst mix can override add logic."
        falsifier = "Risk flags clear and option tilt normalizes with stable catalysts."

    return FlowSignalCandidate(
        symbol=score.symbol,
        score=round(sum(components.values()), 2),
        score_components=components,
        signal_families=families,
        signal_family_count=len(families),
        manager_count=score.manager_count,
        flow_signal=flow_signal,
        flow_signal_squeeze_metrics=flow_signal_sm,
        flow_signal_legacy=flow_signal_legacy,
        flow_buy_ratio=float(flow_buy_ratio) if isinstance(flow_buy_ratio, (int, float)) else None,
        flow_pct_bot=float(flow_pct_bot) if isinstance(flow_pct_bot, (int, float)) else None,
        flow_total_volume=flow_total_volume,
        flow_bought_volume=flow_bought_volume,
        flow_buy_pressure_score=flow_buy_pressure_score,
        portfolio_weight=score.portfolio_weight,
        peer_avg_weight=score.peer_avg_weight,
        five_day_pct=score.five_day_pct,
        trade_action=trade_action,
        action_rationale=rationale,
        trigger=trigger,
        risk=risk,
        falsifier=falsifier,
    )


def build_flow_signal_portfolio(
    *,
    scores: list[SymbolScore],
    actions: list[TradeAction],
    consensus: dict[str, SymbolConsensus],
    institutional_flow: dict[str, Any],
    gw: dict[str, float] | None = None,
    prices: dict[str, dict] | None = None,
    max_positions: int = 25,
    risk: dict[str, Any] | None = None,
) -> dict[str, Any]:
    gw = {str(k).upper(): float(v) for k, v in (gw or {}).items() if k}
    limits = _flow_limits(risk)
    flow_by_symbol, directional_flow = _flow_maps(institutional_flow or {})
    action_by_symbol = {a.symbol: a for a in actions}
    scores_by_symbol = {s.symbol: s for s in scores}

    def _collect_candidates(min_flow_score: float) -> list[FlowSignalCandidate]:
        out: list[FlowSignalCandidate] = []
        for sym, flow_row in _ordered_flow_symbols(institutional_flow or {}, gw):
            if not (
                flow_row.get("buy_ratio") is not None
                or flow_row.get("pct_bot") is not None
                or int(flow_row.get("total_volume") or 0) > 0
            ):
                continue
            score = _resolve_flow_score(sym, scores_by_symbol, consensus, gw)
            if not score:
                continue
            score = _enrich_score_from_market(score, flow_row, prices)
            if score.manager_count < 1 and sym not in directional_flow and sym not in gw:
                continue
            candidate = _score_from_flow_and_signals(
                score=score,
                flow_row=flow_row,
                consensus_row=consensus.get(sym),
                action_by_symbol=action_by_symbol,
            )
            if _passes_white_space_gate(
                candidate,
                sym,
                directional_flow,
                gw,
                min_flow_score=min_flow_score,
                limits=limits,
            ):
                out.append(candidate)
        return out

    candidates = _collect_candidates(min_flow_score=10.0)
    if len(candidates) < 8:
        seen = {c.symbol for c in candidates}
        for candidate in _collect_candidates(min_flow_score=6.0):
            if candidate.symbol not in seen:
                candidates.append(candidate)
                seen.add(candidate.symbol)

    candidates.sort(
        key=lambda c: (
            -c.score,
            -c.signal_family_count,
            -c.manager_count,
            -c.flow_buy_pressure_score,
            -c.flow_bought_volume,
            c.symbol,
        )
    )
    candidate_count = len(candidates)
    min_positions = min(8, max_positions)
    target = min(max_positions, max(min_positions, len(candidates)))
    price_book = _top_up_prices_for_symbols(
        prices,
        [c.symbol for c in candidates[: max(target * 2, min_positions)]],
    )

    def _select_priced(
        book: dict[str, dict],
    ) -> tuple[list[tuple[FlowSignalCandidate, float, float]], list[dict[str, Any]]]:
        priced: list[tuple[FlowSignalCandidate, float, float]] = []
        excluded: list[dict[str, Any]] = []
        for c in candidates:
            if len(priced) >= target:
                break
            ret_1m = _symbol_return(book, c.symbol, "1m")
            ret_3m = _symbol_return(book, c.symbol, "3m")
            if ret_1m is None or ret_3m is None:
                excluded.append(
                    {
                        "symbol": c.symbol,
                        "reason": "missing_return_proxy",
                        "return_1m": ret_1m,
                        "return_3m": ret_3m,
                    }
                )
                continue
            priced.append((c, ret_1m, ret_3m))
        return priced, excluded

    priced_selected, unpriced_exclusions = _select_priced(price_book)
    if len(priced_selected) < min_positions and unpriced_exclusions:
        retry_syms = [row["symbol"] for row in unpriced_exclusions]
        price_book = _top_up_prices_for_symbols(price_book, retry_syms)
        priced_selected, unpriced_exclusions = _select_priced(price_book)

    prices = price_book

    tilted_scores = [
        max(c.score, 0.0) * _flow_tilt_multiplier(c.flow_signal) for c, _, _ in priced_selected
    ]
    tilt_total = sum(tilted_scores) or 1.0
    rows: list[dict[str, Any]] = []
    score_total = sum(max(c.score, 0.0) for c, _, _ in priced_selected) or 1.0
    for idx, (c, ret_1m, ret_3m) in enumerate(priced_selected):
        gw_weight = round(gw.get(c.symbol, 0.0), 6)
        score_weight = round(max(c.score, 0.0) / score_total, 6)
        tilt = round(_flow_tilt_multiplier(c.flow_signal), 4)
        proposed_weight = round((max(c.score, 0.0) * tilt) / tilt_total, 6)
        contrib_1m = round(proposed_weight * ret_1m, 4) if ret_1m is not None else None
        contrib_3m = round(proposed_weight * ret_3m, 4) if ret_3m is not None else None
        delta_vs_gw = round(proposed_weight - gw_weight, 6)
        peer = round(c.peer_avg_weight, 6)
        delta_vs_peer = round(gw_weight - peer, 6)
        posture = _gw_posture(gw_weight, proposed_weight, peer)
        flow_row = flow_by_symbol.get(c.symbol) or {}
        rows.append(
            {
                "symbol": c.symbol,
                "rank": idx + 1,
                "score": c.score,
                "score_components": c.score_components,
                "signal_families": c.signal_families,
                "signal_family_count": c.signal_family_count,
                "manager_count": c.manager_count,
                "flow_signal": c.flow_signal,
                "flow_signal_squeeze_metrics": c.flow_signal_squeeze_metrics,
                "flow_signal_legacy": c.flow_signal_legacy,
                "flow_tilt_multiplier": tilt,
                "flow_tilt_multiplier_legacy": round(
                    _flow_tilt_multiplier(c.flow_signal_legacy, "legacy"), 4
                ),
                "flow_impact_label": _flow_impact_label(c.flow_signal, tilt),
                "flow_impact_label_legacy": _flow_impact_label(
                    c.flow_signal_legacy, _flow_tilt_multiplier(c.flow_signal_legacy, "legacy"), "legacy"
                ),
                "score_weight": score_weight,
                "flow_buy_ratio": c.flow_buy_ratio,
                "flow_pct_bot": c.flow_pct_bot,
                "flow_dpi_pct": c.flow_pct_bot,
                "flow_pct_bot_legacy": flow_row.get("pct_bot_legacy"),
                "flow_total_volume": c.flow_total_volume,
                "flow_bought_volume": c.flow_bought_volume,
                "flow_buy_pressure_score": round(c.flow_buy_pressure_score, 2),
                "return_1m": ret_1m,
                "return_3m": ret_3m,
                "return_contribution_1m": contrib_1m,
                "return_contribution_3m": contrib_3m,
                "portfolio_weight": c.portfolio_weight,
                "gw_weight": gw_weight,
                "gw_weight_pct": round(gw_weight * 100.0, 2),
                "proposed_weight": proposed_weight,
                "proposed_weight_pct": round(proposed_weight * 100.0, 2),
                "weight_delta_vs_gw": delta_vs_gw,
                "weight_delta_vs_gw_pct": round(delta_vs_gw * 100.0, 2),
                "peer_avg_weight": peer,
                "peer_avg_weight_pct": round(peer * 100.0, 2),
                "weight_delta_gw_vs_peer": delta_vs_peer,
                "five_day_pct": (
                    c.five_day_pct
                    if c.five_day_pct is not None
                    else _symbol_return(prices, c.symbol, "5d")
                ),
                "in_gw_portfolio": gw_weight > 0,
                "gw_posture": posture,
                "gw_posture_label": _gw_posture_label(posture),
                "trade_action": c.trade_action,
                "rationale": c.action_rationale,
                "trigger": c.trigger,
                "risk": c.risk,
                "falsifier": c.falsifier,
            }
        )

    governance = _apply_flow_sleeve_governance(rows, limits)
    for row in rows:
        ret_1m = row.get("return_1m")
        ret_3m = row.get("return_3m")
        weight = float(row.get("proposed_weight") or 0)
        row["return_contribution_1m"] = (
            round(weight * ret_1m, 4) if ret_1m is not None else None
        )
        row["return_contribution_3m"] = (
            round(weight * ret_3m, 4) if ret_3m is not None else None
        )

    gw_comparison = _build_gw_comparison_summary(rows, gw)
    performance = _build_performance_vs_gw(rows, gw, prices or {})
    flow_pressure = _build_flow_pressure_summary(rows, prices or {})
    return {
        "status": "ok",
        "title": "Flow + Signals Portfolio",
        "max_positions": max_positions,
        "candidate_count": candidate_count,
        "position_count": len(rows),
        "excluded_unpriced_count": len(unpriced_exclusions),
        "excluded_unpriced": unpriced_exclusions,
        "selection_note": (
            f"{candidate_count} names passed flow+signal rules (min "
            f"{limits['min_signal_family_count']} signal families); "
            f"{len(unpriced_exclusions)} excluded for missing 1M/3M return proxies."
        ),
        "governance": governance,
        "gw_comparison": gw_comparison,
        "performance_vs_gw": performance,
        "flow_pressure": flow_pressure,
        "methodology": {
            "scoring_components": [
                {
                    "key": "manager",
                    "max_points": 25,
                    "rule": "Tracked-manager overlap, consensus holder count, primary-manager exposure, and option tilt from public 13F data.",
                },
                {
                    "key": "catalyst",
                    "max_points": 20,
                    "rule": "Classified news events such as capex signals, contract wins, financing risk, regulatory risk, supply constraints, and earnings revisions.",
                },
                {
                    "key": "portfolio_fit",
                    "max_points": 12,
                    "rule": "Current portfolio ownership or strong manager consensus gives context for add, trim, hold, or white-space review.",
                },
                {
                    "key": "price_action",
                    "max_points": 10,
                    "rule": "Recent price movement gates entry discipline; moderate strength and large drawdowns are treated differently.",
                },
                {
                    "key": "option_tilt",
                    "max_points": 5,
                    "rule": "Call-heavy public filings can add support; put-heavy filings can subtract or force risk review.",
                },
            ],
            "promotion_rules": [
                f"Names need at least {limits['min_signal_family_count']} signal families (Trade OS risk.yaml), except current GW holdings.",
                "TRF flow uses SqueezeMetrics DPI bands: ≥45% buy-lean, <35% sell-lean (short-exempt excluded); not literal net buying.",
                "Sleeve weights capped at risk.yaml limits (15% name / 45% bucket); study-only, not live tickets.",
                "Every row carries a trigger, risk, and falsifier; validate DPI vs forward returns before sizing.",
            ],
        },
        "positions": rows,
    }
