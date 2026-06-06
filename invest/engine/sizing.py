from __future__ import annotations

from dataclasses import dataclass

from invest.engine.scoring import SymbolScore
from invest.thesis_buckets import normalize_bucket


def bucket_copy(table: dict[str, str], bucket: str, *, default_key: str = "unmapped") -> str:
    key = normalize_bucket(bucket)
    return table.get(key) or table.get(bucket) or table.get(default_key, "")


@dataclass
class TradeAction:
    symbol: str
    bucket: str
    action: str
    trade_action: str
    current_weight: float
    target_weight: float
    recommended_delta_weight: float
    post_action_weight: float
    rationale: str
    reason: str
    risk_flags: list[str]
    constraint_notes: list[str]
    confidence: int
    score: float
    signal_family_count: int
    manager_count: int
    peer_avg_weight: float = 0.0
    five_day_pct: float | None = None
    contribution_pct: float | None = None
    event_types: list[str] | None = None
    hedge_weight: float = 0.0
    priority: int = 0


BUCKET_FALSIFIERS = {
    "semis_ai_hardware": "Order growth, backlog, or gross margin inflects down while capex expectations stay elevated.",
    "ai_platforms": "AI product usage grows without durable revenue, retention, or operating leverage.",
    "ai_datacenter_compute": "Utilization, customer quality, or financing terms deteriorate despite AI demand headlines.",
    "ai_power_infrastructure": "Order growth slows, backlog slips, or pricing power fades despite AI power demand headlines.",
    "ai_utilities_generation": "Contracted load fails to convert into durable rate-base or long-duration revenue.",
    "ai_energy_services": "Commodity prices, activity levels, or balance sheets deteriorate faster than demand improves.",
    "ai_software": "AI features fail to expand NRR, pricing power, or gross margin within two quarters.",
    "ai_financials": "AI efficiency gains fail to show up in unit economics or loss ratios.",
    "unmapped": "Thesis bucket is unclear; do not size until mapped.",
}

BUCKET_RISKS = {
    "semis_ai_hardware": "AI hardware winners can suffer sharp multiple compression if hyperscaler capex growth slows or supply catches up.",
    "ai_platforms": "Platform leaders can monetize AI slowly while spending aggressively, compressing margins before revenue catches up.",
    "ai_datacenter_compute": "GPU clouds and data-center operators can look cheap on demand but still face financing, customer concentration, and capex-cycle risk.",
    "ai_power_infrastructure": "Datacenter power and grid equipment names can re-rate on AI demand but still face order timing, competition, and execution risk.",
    "ai_utilities_generation": "Utilities and generators can face regulatory, fuel-cost, and project-timing risk even when AI-load demand is real.",
    "ai_energy_services": "Energy services and commodity-linked names remain cyclical and can de-rate quickly when activity or pricing rolls over.",
    "ai_software": "Software multiples can compress if AI spend is treated as cost rather than revenue driver.",
    "ai_financials": "Regulatory friction or credit cycles can overwhelm AI-driven efficiency narratives.",
    "unmapped": "Unmapped names can look cheap on narrative alone without a durable earnings path.",
}


def _fmt_pct(value: float) -> str:
    return f"{value * 100:.1f}"


def propose_action(score: SymbolScore, limits: dict) -> TradeAction | None:
    """Risk-aware sizing inspired by 13F cloning + conviction overlays (Cohen et al.; Schroeder & Posch 2024)."""
    cfg = limits["limits"]
    sz = limits["sizing"]
    cur = score.portfolio_weight
    peer = score.peer_avg_weight
    max_delta = cfg["max_one_ticket_delta"]
    risk_trim_fraction = sz.get("risk_trim_fraction", 0.20)
    hold_hedge_min_score = sz.get("hold_hedge_min_score", 50)
    hold_hedge_min_mgr = sz.get("hold_hedge_min_managers", 10)
    risk_flags: list[str] = []
    constraints: list[str] = []

    trade_action = "hold"
    target = cur
    delta = 0.0
    hedge_weight = 0.0
    rationale = "No material signal change versus focus-fund context."
    reason = rationale
    action = "Hold"

    if score.put_heavy and cur > 0:
        risk_flags.append("put_heavy_13f")
        rationale = "Owned position has a risk catalyst or put-heavy 13F signal."
        reason = rationale
        risk_trim = min(max_delta, max(0.01, cur * risk_trim_fraction))
        if score.score >= hold_hedge_min_score and score.manager_count >= hold_hedge_min_mgr:
            trade_action = "hold"
            hedge_weight = sz.get("hedge_budget_pct", 0.01)
            action = f"Hold at {_fmt_pct(cur)}%; do not add, and keep risk budget at {_fmt_pct(hedge_weight)}%."
            priority = 95
        else:
            trade_action = "trim"
            delta = -risk_trim
            target = cur + delta
            action = f"Trim {_fmt_pct(abs(delta))}% to {_fmt_pct(target)}% until risk flags clear."
            priority = 95
    elif cur == 0 and score.manager_count >= 3 and score.signal_family_count >= cfg["min_signal_family_count"]:
        trade_action = "add"
        starter = sz["starter_add_pct"]
        delta = min(max_delta, starter)
        target = cur + delta
        action = (
            f"Add +{_fmt_pct(delta)}% starter now to {_fmt_pct(target)}%; "
            f"build toward {_fmt_pct(sz['starter_target_pct'])}% target on a cleaner entry."
        )
        rationale = "Multiple tracked managers own it and at least two signal families confirm, but the portfolio has no weight."
        reason = rationale
        priority = int(min(90, score.score))
    elif peer > cur + sz["peer_gap_add_threshold"] and score.signal_family_count >= cfg["min_signal_family_count"]:
        trade_action = "add"
        gap = peer - cur
        delta = min(max_delta, gap * 0.5)
        target = cur + delta
        action = f"Add +{_fmt_pct(delta)}% to {_fmt_pct(target)}% target versus focus-fund sizing."
        rationale = "Focus-manager top-position weight is materially above current portfolio weight."
        reason = rationale
        priority = int(min(85, score.score))

    if abs(delta) < 1e-6 and trade_action == "hold" and score.score >= 35 and peer > cur:
        trade_action = "watch"
        action = "Watch only; risk controls blocked the add until constraints clear."
        rationale = "Focus-manager top-position weight is materially above current portfolio weight."
        constraints.append("daily_turnover_cap")
        priority = int(min(70, score.score))

    post = round(cur + delta, 6)
    target = round(target if target else post, 6)
    confidence = min(95, int(50 + score.score * 0.8 + score.manager_count * 2))

    if trade_action == "hold" and not risk_flags and abs(delta) < 1e-6:
        return None

    return TradeAction(
        symbol=score.symbol,
        bucket=score.bucket,
        action=action,
        trade_action=trade_action,
        current_weight=cur,
        target_weight=target,
        recommended_delta_weight=round(delta, 6),
        post_action_weight=post,
        rationale=rationale,
        reason=reason,
        risk_flags=risk_flags,
        constraint_notes=constraints,
        confidence=confidence,
        score=score.score,
        signal_family_count=score.signal_family_count,
        manager_count=score.manager_count,
        peer_avg_weight=score.peer_avg_weight,
        five_day_pct=score.five_day_pct,
        event_types=score.event_types,
        hedge_weight=hedge_weight,
        priority=priority if priority else int(score.score),
    )


def apply_turnover_cap(actions: list[TradeAction], max_turnover: float) -> list[TradeAction]:
    """Cap discretionary adds; preserve full risk trims (put-heavy 13F de-risking)."""
    risk_trims = [a for a in actions if a.trade_action == "trim" and "put_heavy_13f" in a.risk_flags]
    other = [a for a in actions if a not in risk_trims]
    risk_total = sum(abs(a.recommended_delta_weight) for a in risk_trims)
    other_total = sum(abs(a.recommended_delta_weight) for a in other if a.trade_action in ("add", "trim"))
    budget_left = max(0.0, max_turnover - risk_total)
    if other_total <= budget_left:
        return actions
    scale = budget_left / other_total if other_total else 1.0
    for a in other:
        if a.trade_action in ("add", "trim") and a.recommended_delta_weight:
            a.recommended_delta_weight = round(a.recommended_delta_weight * scale, 6)
            a.post_action_weight = round(a.current_weight + a.recommended_delta_weight, 6)
            a.target_weight = a.post_action_weight
            a.constraint_notes = list(set(a.constraint_notes + ["daily_turnover_cap"]))
            if a.trade_action == "add":
                a.action = f"Add +{_fmt_pct(a.recommended_delta_weight)}% (capped by daily turnover budget)."
            elif a.trade_action == "trim":
                a.action = f"Trim {_fmt_pct(abs(a.recommended_delta_weight))}% (capped by daily turnover budget)."
    return actions


def enrich_action_row(action: TradeAction, as_of: str) -> dict:
    """Map to Thelma Finance dashboard schema (portfolio_weight, peer_avg, etc.)."""
    delta = action.recommended_delta_weight
    return {
        "symbol": action.symbol,
        "bucket": action.bucket,
        "action": action.action,
        "trade_action": action.trade_action,
        "why": action.reason,
        "rationale": action.rationale,
        "current_weight": action.current_weight,
        "portfolio_weight": action.current_weight,
        "peer_avg_weight": action.peer_avg_weight,
        "target_weight": action.target_weight,
        "post_action_weight": action.post_action_weight,
        "recommended_delta_weight": delta,
        "five_day_pct": action.five_day_pct,
        "contribution_pct": action.contribution_pct,
        "priority": action.priority,
        "score": action.score,
        "confidence": action.confidence,
        "signal_family_count": action.signal_family_count,
        "manager_count": action.manager_count,
        "event_types": action.event_types or [],
        "risk_flags": action.risk_flags,
        "constraint_notes": action.constraint_notes,
        "hedge_weight": action.hedge_weight,
        "approval_required": True,
        "order_execution": "none",
        "sizing_basis": "approval-only portfolio-weight target delta for the trade feed",
        "sizing_summary": action.action,
        "as_of": as_of,
    }
