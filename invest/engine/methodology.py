from __future__ import annotations

from collections import Counter
from typing import Any

from invest.engine.macro import MACRO_TAPE
from invest.engine.manager_enrich import watchlist_symbols
from invest.engine.trading_engine import count_priced_symbols
from invest.engine.scoring import SymbolScore
from invest.engine.sizing import TradeAction

METHODOLOGY_VERSION = "2026-05-live-assistant-v1"
METHODOLOGY_SUMMARY = (
    "Thelma Finance ranks watchlist names by independent public-market signal families, "
    "constrains sizing with portfolio risk limits, and publishes approval-only portfolio-weight trade targets."
)

SCORING_COMPONENTS: tuple[dict[str, Any], ...] = (
    {
        "key": "manager",
        "max_points": 25,
        "rule": (
            "Tracked-manager overlap, consensus holder count, primary-manager exposure, "
            "and option tilt from public 13F data."
        ),
    },
    {
        "key": "catalyst",
        "max_points": 20,
        "rule": (
            "Classified news events such as capex signals, contract wins, financing risk, "
            "regulatory risk, supply constraints, and earnings revisions."
        ),
    },
    {
        "key": "portfolio_fit",
        "max_points": 12,
        "rule": (
            "Current portfolio ownership or strong manager consensus gives context for "
            "add, trim, hold, or white-space review."
        ),
    },
    {
        "key": "price_action",
        "max_points": 10,
        "rule": (
            "Recent price movement gates entry discipline; moderate strength and large drawdowns "
            "are treated differently."
        ),
    },
    {
        "key": "option_tilt",
        "max_points": 5,
        "rule": (
            "Call-heavy public filings can add support; put-heavy filings can subtract or force risk review."
        ),
    },
)

PROMOTION_RULES: tuple[str, ...] = (
    "Names with at least two independent signal families are eligible for higher-priority study.",
    "Owned names with financing, regulatory, crowding, or put-heavy risk can override add logic into trim, hold, or review.",
    "White-space long ideas require manager support, signal density, and entry discipline before a starter target.",
    "Every recommendation carries a trigger, risk, and falsifier; none are live execution instructions.",
)

PIPELINE_CADENCE: tuple[dict[str, str], ...] = (
    {
        "kind": "premarket",
        "when": "8:00 AM ET on NYSE trading days",
        "purpose": "Refresh holdings, filings, overnight catalysts, macro tape, and trade tickets before the open.",
    },
    {
        "kind": "postmarket",
        "when": "4:30 PM ET on NYSE trading days",
        "purpose": "Refresh end-of-day price action, attribution, catalysts, and follow-up ticket state.",
    },
    {
        "kind": "weekly",
        "when": "Sunday morning ET",
        "purpose": "Run full idea study, thesis/falsifier review, and weekly opportunity/risk queue.",
    },
)

PIPELINE_STEPS: tuple[dict[str, str], ...] = (
    {"key": "filings", "label": "SEC 13F refresh", "source": "Public EDGAR manager filings"},
    {
        "key": "broker_sync",
        "label": "Private position sync",
        "source": "Private read-only position feed plus optional manual sleeves",
    },
    {
        "key": "news",
        "label": "Catalyst classification",
        "source": "Configured RSS/news queries and event rules",
    },
    {
        "key": "prices",
        "label": "Price and return windows",
        "source": "Public chart data for watchlist and macro symbols",
    },
    {
        "key": "earnings",
        "label": "Earnings and filing windows",
        "source": "Manual dates, SEC company submissions, and news-derived guidance signals",
    },
    {
        "key": "risk",
        "label": "Risk and sizing controls",
        "source": "Configured portfolio limits before publishing tickets",
    },
    {
        "key": "portfolio_construction",
        "label": "Portfolio construction",
        "source": "Supervised forward-alpha ranker, calibrated residual returns, constrained objective optimization, factor neutrality, volatility targeting, attribution, and persistent decision ledger",
    },
    {
        "key": "learning",
        "label": "Learning roadmap",
        "source": "LightGBM/XGBoost-style supervised ranker first; contextual bandit from paper trades next with off-policy evaluation; CQL/IQL/BCQ-style offline RL only after enough ledger outcomes; learning emits scores or expected-return deltas, while the optimizer remains the sizing safety layer",
    },
    {"key": "privacy", "label": "Public sanitizer", "source": "Weights-only JSON and privacy scan"},
    {
        "key": "warehouse",
        "label": "Private warehouse sync",
        "source": "Neon Postgres run history and decision ledger",
    },
)

PUBLIC_PRIVACY = {
    "mode": "weights_only",
    "published_artifacts": ["web/data/latest.json", "web/data/reports.json"],
    "stripped_fields": [
        "account identifiers",
        "broker names",
        "share quantities",
        "cost basis",
        "market value",
        "estimated notional",
        "estimated share count",
        "private brokerage transactions",
        "raw private payloads",
    ],
}


def _dominant_signal_families(scores: list[SymbolScore]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    for score in scores:
        for family in score.signal_families:
            counts[family] += 1
    return [{"family": family, "count": count} for family, count in counts.most_common()]


def _constraint_flags(actions: list[TradeAction]) -> list[str]:
    flags: list[str] = []
    seen: set[str] = set()
    for action in actions:
        for flag in [*action.risk_flags, *action.constraint_notes]:
            key = flag.lower()
            if key not in seen:
                seen.add(key)
                flags.append(key)
    return flags


def build_source_statuses(
    *,
    portfolio_count: int,
    portfolio_detail: str | None,
    manager_count: int,
    managers_refreshed: int,
    news_count: int,
    priced_count: int,
    earnings_count: int,
) -> list[dict[str, str]]:
    return [
        {
            "label": "Broker positions",
            "source": "broker_positions",
            "status": "ok",
            "detail": portfolio_detail or f"{portfolio_count} current broker/account rows available",
        },
        {
            "label": "Manager 13F radar",
            "source": "manager_13f",
            "status": "ok" if managers_refreshed >= manager_count else "partial",
            "detail": f"{managers_refreshed}/{manager_count} managers have stored filings.",
        },
        {
            "label": "News catalysts",
            "source": "news",
            "status": "ok",
            "detail": (
                f"{news_count} recent items classified."
                if news_count
                else "No recent catalysts classified in this run."
            ),
        },
        {
            "label": "Market prices",
            "source": "prices",
            "status": "ok" if priced_count else "partial",
            "detail": f"{priced_count} symbols priced.",
        },
        {
            "label": "Earnings calendar",
            "source": "earnings",
            "status": "ok",
            "detail": f"{earnings_count} events or filing markers.",
        },
    ]


def build_methodology_block(
    *,
    scores: list[SymbolScore],
    actions: list[TradeAction],
    approval_tickets: list[dict],
    risk: dict,
    gw: dict[str, float],
    manager_count: int,
    managers_refreshed: int,
    news_count: int,
    priced_count: int,
    earnings_count: int,
    news_query_count: int,
    session: str = "premarket",
    rebuilt_at: str | None = None,
    portfolio_source: str | None = None,
    portfolio_detail: str | None = None,
) -> dict[str, Any]:
    watchlist = watchlist_symbols(gw, scores)
    min_families = int(risk.get("limits", {}).get("min_signal_family_count", 2))
    confirmed_scores = [
        s
        for s in scores
        if s.symbol in watchlist
        and s.signal_family_count >= min_families
        and (s.manager_count >= 1 or s.portfolio_weight > 0)
    ]
    confirmed_cards = len(confirmed_scores)
    source_statuses = build_source_statuses(
        portfolio_count=len(gw),
        portfolio_detail=portfolio_detail,
        manager_count=manager_count,
        managers_refreshed=managers_refreshed,
        news_count=news_count,
        priced_count=priced_count,
        earnings_count=earnings_count,
    )
    limits = dict(risk.get("limits", {}))
    limits["no_add_symbol_count"] = 0
    limits["watch_only_symbol_count"] = sum(1 for action in actions if action.trade_action == "watch")
    constraint_flags = _constraint_flags(actions)
    score_components_seen = sorted({component["key"] for component in SCORING_COMPONENTS})

    return {
        "version": METHODOLOGY_VERSION,
        "session": session,
        "updated_by_backend": True,
        "summary": METHODOLOGY_SUMMARY,
        "current_run": {
            "confirmed_card_count": confirmed_cards,
            "dominant_signal_families": _dominant_signal_families(confirmed_scores),
            "earnings_event_count": earnings_count,
            "open_approval_ticket_count": len(approval_tickets),
            "recommendation_posture": "normal",
            "rebuilt_at": rebuilt_at,
            "data_mode": "live_public",
            "live_sources": [
                "sec_edgar_13f",
                "sec_edgar_form4",
                "google_news_rss",
                "yfinance_prices",
                *(["positions_feed"] if portfolio_source and portfolio_source != "gw_portfolio_yaml" else []),
            ],
            "configured_sources": [
                "gw_portfolio.yaml",
                "config/risk.yaml",
                "config/buckets.yaml",
                "config/managers.yaml",
            ],
            "unavailable_in_public_replica": [
                "private_broker_sync",
                "neon_warehouse",
            ],
            "source_statuses": source_statuses,
        },
        "pipeline": {
            "cadence": list(PIPELINE_CADENCE),
            "commands": [
                "python3 -m invest pipeline --kind premarket --privacy public",
                "python3 -m invest pipeline --kind postmarket --privacy public",
                "python3 -m invest pipeline --kind weekly --privacy public",
            ],
            "configured_inputs": {
                "focus_manager_count": manager_count,
                "macro_symbol_count": len(MACRO_TAPE),
                "manager_count": manager_count,
                "manual_earnings_event_count": 0,
                "news_query_count": news_query_count,
                "sec_company_marker_count": 0,
                "watchlist_symbol_count": len(watchlist),
            },
            "steps": list(PIPELINE_STEPS),
        },
        "scoring_model": {
            "components": list(SCORING_COMPONENTS),
            "promotion_rules": list(PROMOTION_RULES),
            "score_components_seen": score_components_seen,
        },
        "risk_and_sizing": {
            "approval_required": True,
            "constraint_flags_observed": constraint_flags,
            "limits": limits,
            "order_execution": "none",
            "private_ticket_fields": ["estimated notional", "estimated share count"],
            "sizing_unit": "portfolio_weight",
            "scoring": risk.get("scoring", {}),
            "sizing": risk.get("sizing", {}),
        },
        "public_privacy": PUBLIC_PRIVACY,
    }
