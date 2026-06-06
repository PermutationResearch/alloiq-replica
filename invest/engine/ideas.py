from __future__ import annotations

from typing import Any

from invest.engine.consensus import ManagerHolding, SymbolConsensus
from invest.engine.manager_enrich import watchlist_symbols
from invest.engine.scoring import SymbolScore
from invest.engine.sizing import BUCKET_FALSIFIERS, BUCKET_RISKS, TradeAction

BUCKET_TRIGGERS: dict[str, str] = {
    "semis_ai_hardware": (
        "Check whether hyperscaler capex converts into orders, backlog, utilization, "
        "and pricing power for this company."
    ),
    "ai_platforms": (
        "Require proof that AI usage is translating into durable revenue or operating leverage."
    ),
    "ai_datacenter_compute": (
        "Verify contract size, duration, counterparty quality, margins, funding, "
        "and whether revenue timing is near term."
    ),
    "ai_power_infrastructure": (
        "Confirm order growth, backlog, and pricing power for datacenter power, thermal, and grid equipment."
    ),
    "ai_utilities_generation": (
        "Confirm contracted AI-load demand converts into rate-base growth or long-duration revenue."
    ),
    "ai_energy_services": (
        "Track commodity prices, activity levels, and balance-sheet support versus AI buildout demand."
    ),
    "ai_software": (
        "Confirm that AI features expand NRR, pricing power, or gross margin within two quarters."
    ),
    "ai_financials": (
        "Look for AI efficiency gains in unit economics or loss ratios, not just narrative."
    ),
}


BUCKET_RESEARCH_QUESTIONS: dict[str, list[str]] = {
    "semis_ai_hardware": [
        "Do order books and backlog support the current capex narrative?",
        "Is gross margin holding as supply normalizes?",
        "Are hyperscaler customers diversifying away from this vendor?",
    ],
    "ai_platforms": [
        "Is AI usage converting into paid adoption or ARPU expansion?",
        "Are inference costs falling faster than monetization?",
        "Does capex guidance still map to revenue growth within two quarters?",
    ],
    "ai_datacenter_compute": [
        "What is the contract duration and counterparty credit quality?",
        "Are utilization and pricing power improving quarter over quarter?",
        "Is financing available on terms that support equity upside?",
    ],
    "ai_power_infrastructure": [
        "Are order books and backlog supporting datacenter power and grid equipment demand?",
        "Is pricing power holding as competition and supply normalize?",
        "Are interconnection and delivery timelines still feasible?",
    ],
    "ai_utilities_generation": [
        "Is contracted AI-load demand converting into rate-base or long-duration revenue?",
        "Are regulatory approvals and fuel-cost assumptions still intact?",
        "Does the generation mix support durable returns through the cycle?",
    ],
    "ai_energy_services": [
        "Are activity levels and pricing supporting cash flow through the cycle?",
        "Is balance-sheet leverage compatible with commodity volatility?",
        "Does AI infrastructure demand offset cyclical headwinds?",
    ],
    "ai_financials": [
        "Are AI efficiency gains visible in unit economics or loss ratios?",
        "Is regulatory risk manageable relative to growth?",
    ],
    "ai_software": [
        "Are AI features showing up in NRR, expansion, or win rates?",
        "Is the moat durable versus platform bundling?",
    ],
}


def _research_questions(bucket: str, study_type: str) -> list[str]:
    base = list(BUCKET_RESEARCH_QUESTIONS.get(bucket, BUCKET_RESEARCH_QUESTIONS["ai_datacenter_compute"]))
    if study_type == "hedge/avoidance study":
        base.insert(0, "Does put-heavy manager positioning reflect a real downside catalyst?")
    elif study_type == "catalyst-confirmed white-space study":
        base.insert(0, "Does the recent catalyst change the 12-month revenue path enough to justify a starter?")
    return base[:4]


def sec_value_to_dollars(raw: float) -> float:
    """Convert SEC 13F value field to dollars (usually thousands; large rows may already be dollars)."""
    if raw <= 0:
        return 0.0
    if raw >= 1_000_000:
        return raw
    return raw * 1000.0


def _fmt_money(value: float | None) -> str:
    if value is None:
        return ""
    return f"${value:,.0f}"


def _primary_filing_value(symbol: str, holdings: list[ManagerHolding]) -> float | None:
    values = [sec_value_to_dollars(h.long_value) for h in holdings if h.symbol == symbol and h.long_value > 0]
    return max(values) if values else None


def _tracked_common_value(symbol: str, holdings: list[ManagerHolding]) -> float | None:
    total = sum(sec_value_to_dollars(h.long_value) for h in holdings if h.symbol == symbol and h.long_value > 0)
    return total if total > 0 else None


def _study_type_and_setup(score: SymbolScore, macro_regime: str) -> tuple[str, str]:
    sym = score.symbol
    if score.put_heavy and score.portfolio_weight > 0:
        return (
            "hedge/avoidance study",
            f"{sym} has tracked option caution while the macro regime is {macro_regime}.",
        )
    if (
        score.portfolio_weight == 0
        and score.manager_count >= 1
        and score.event_types
        and any(event != "general_news" for event in score.event_types)
    ):
        catalyst = next((event for event in score.event_types if event != "general_news"), score.event_types[0])
        return (
            "catalyst-confirmed white-space study",
            f"{sym} is not owned, has manager support, and recent catalysts ({catalyst}) justify fresh underwriting.",
        )
    return (
        "portfolio-context study",
        "Portfolio context is redacted in the public build; evaluate this symbol against your own exposure.",
    )


def _build_evidence(
    score: SymbolScore,
    holdings: list[ManagerHolding],
    primary_filing: float | None,
) -> str:
    parts = [
        f"score {score.score:.2f}",
        f"{score.signal_family_count} signal families",
        f"{score.news_count} news hits",
        f"{score.manager_count} tracked common holders",
    ]
    if score.event_types:
        parts.append(f"events {', '.join(score.event_types[:4])}")
    if primary_filing:
        parts.append(f"primary filing value {_fmt_money(primary_filing)}")
    tracked = _tracked_common_value(score.symbol, holdings)
    if tracked:
        parts.append(f"tracked common value {_fmt_money(tracked)}")
    if score.five_day_pct is not None:
        parts.append(f"5d {score.five_day_pct:.2f}%")
    return "; ".join(parts) + "."


def build_study_ideas(
    scores: list[SymbolScore],
    consensus: dict[str, SymbolConsensus],
    holdings: list[ManagerHolding],
    actions: list[TradeAction],
    gw: dict[str, float],
    macro_regime: str,
    limit: int = 15,
    include_research_questions: bool = False,
) -> list[dict[str, Any]]:
    watchlist = watchlist_symbols(gw, scores)
    action_by_symbol = {a.symbol: a for a in actions}
    candidates = [
        s
        for s in scores
        if s.symbol in watchlist
        and s.signal_family_count >= 2
        and (s.manager_count >= 1 or s.portfolio_weight > 0)
        and s.score >= 30
    ]
    candidates.sort(key=lambda s: (-s.score, -s.manager_count, s.symbol))

    ideas: list[dict[str, Any]] = []
    for rank, score in enumerate(candidates[:limit], start=1):
        study_type, setup = _study_type_and_setup(score, macro_regime)
        action = action_by_symbol.get(score.symbol)
        bucket = score.bucket or "unmapped"
        idea: dict[str, Any] = {
                "symbol": score.symbol,
                "bucket": bucket,
                "type": study_type,
                "setup": setup,
                "recommended_action": "Refresh thesis and catalyst path.",
                "evidence": _build_evidence(score, holdings, _primary_filing_value(score.symbol, holdings)),
                "trigger": BUCKET_TRIGGERS.get(bucket, BUCKET_TRIGGERS["ai_datacenter_compute"]),
                "risk": BUCKET_RISKS.get(bucket, BUCKET_RISKS["unmapped"]),
                "falsifier": BUCKET_FALSIFIERS.get(bucket, BUCKET_FALSIFIERS["unmapped"]),
                "score": score.score,
                "score_components": score.score_components,
                "signal_families": score.signal_families,
                "event_types": score.event_types,
                "portfolio_weight": score.portfolio_weight,
                "recommended_delta_weight": action.recommended_delta_weight if action else 0.0,
                "rank": rank,
            }
        if include_research_questions:
            idea["research_questions"] = _research_questions(bucket, study_type)
        ideas.append(idea)
    return ideas
