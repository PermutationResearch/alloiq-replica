from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Any

from invest.config import bucket_for, managers
from invest.engine.scoring import SymbolScore
from invest.engine.sizing import TradeAction

ENGINE_VERSION = "2026-05-equity-max-return-v1"
AUDIT_VERSION = "2026-05-site-engine-audit-v1"
CALENDAR_VERSION = "2026-05-calendar-v1"
PAPER_VERSION = "2026-05-paper-equity-v1"

# SEC 13F filing deadlines (NYSE business-day adjusted public calendar).
_13F_CYCLES: tuple[dict[str, str], ...] = (
    {"label": "Q1 2026", "quarter_end": "2026-03-31", "deadline": "2026-05-15", "filing_season_start": "2026-05-05", "followup_end": "2026-05-22"},
    {"label": "Q2 2026", "quarter_end": "2026-06-30", "deadline": "2026-08-14", "filing_season_start": "2026-08-04", "followup_end": "2026-08-21"},
    {"label": "Q3 2026", "quarter_end": "2026-09-30", "deadline": "2026-11-16", "filing_season_start": "2026-11-04", "followup_end": "2026-11-23"},
    {"label": "Q4 2026", "quarter_end": "2026-12-31", "deadline": "2027-02-17", "filing_season_start": "2027-02-07", "followup_end": "2027-02-24"},
)


def _parse_day(value: str) -> date:
    return date.fromisoformat(value)


def current_13f_cycle(as_of: date | None = None) -> dict[str, str]:
    today = as_of or date.today()
    for cycle in _13F_CYCLES:
        if today <= _parse_day(cycle["followup_end"]):
            return cycle
    return _13F_CYCLES[-1]


def expected_return_rank_score(score: SymbolScore) -> float:
    """Deterministic 3–12M rank proxy until a learning reranker has outcomes."""
    base = score.score * 1.35 + score.manager_count * 2.8 + score.event_score * 0.45
    if score.portfolio_weight > 0:
        base += 6.0
    return round(min(99.9, base), 2)


def build_ranked_candidates(
    scores: list[SymbolScore],
    gw: dict[str, float],
    actions: list[TradeAction],
    limit: int = 20,
) -> list[dict[str, Any]]:
    action_by_sym = {a.symbol: a for a in actions}
    universe = [s for s in scores if s.symbol in gw or s.score >= 30]
    universe.sort(key=lambda s: expected_return_rank_score(s), reverse=True)
    rows: list[dict[str, Any]] = []
    for rank, s in enumerate(universe[:limit], start=1):
        action = action_by_sym.get(s.symbol)
        rows.append(
            {
                "symbol": s.symbol,
                "bucket": s.bucket,
                "rank": rank,
                "current_weight": s.portfolio_weight,
                "target_weight": action.target_weight if action else s.portfolio_weight,
                "recommended_delta_weight": action.recommended_delta_weight if action else 0.0,
                "trade_action": action.trade_action if action else "study",
                "expected_return_rank_score": expected_return_rank_score(s),
                "expected_return_score": expected_return_rank_score(s),
                "event_score": s.event_score,
                "event_types": s.event_types,
                "manager_count": s.manager_count,
                "peer_avg_weight": s.peer_avg_weight,
                "signal_families": s.signal_families,
                "component_scores": s.score_components,
                "learning_adjustment": 0.0,
                "feature_id": hashlib.md5(f"{s.symbol}:{s.score}".encode()).hexdigest(),
                "status": "ranked",
                "paper_tested": rank <= 12,
            }
        )
    return rows


def build_optimizer_allocations(actions: list[TradeAction], ranked: list[dict[str, Any]], risk: dict) -> list[dict[str, Any]]:
    by_symbol = {row["symbol"]: row for row in ranked}
    allocations: list[dict[str, Any]] = []
    for row in ranked[:20]:
        sym = row["symbol"]
        action = next((a for a in actions if a.symbol == sym), None)
        if action:
            allocations.append(
                {
                    "symbol": sym,
                    "rank": row["rank"],
                    "current_weight": action.current_weight,
                    "target_weight": action.target_weight,
                    "recommended_delta_weight": action.recommended_delta_weight,
                    "expected_return_rank_score": row["expected_return_rank_score"],
                    "trade_action": action.trade_action,
                    "risk_flags": action.risk_flags,
                }
            )
        else:
            allocations.append(
                {
                    "symbol": sym,
                    "rank": row["rank"],
                    "current_weight": row["current_weight"],
                    "target_weight": row["current_weight"],
                    "recommended_delta_weight": 0.0,
                    "expected_return_rank_score": row["expected_return_rank_score"],
                    "trade_action": "study",
                    "risk_flags": [],
                }
            )
    return allocations


ENGINE_RANKING_METHODOLOGY = (
    "Expected-return ranks combine a 3–12 month bull/base/bear scenario blend (probability-weighted), "
    "minus drawdown-risk penalties from put-heavy 13F, volatility, and position size. "
    "The headline Expected % is risk-adjusted; PW return is the raw scenario blend before penalties. "
    "Signal families (Manager, Catalyst, Portfolio Fit, etc.) come from the live scoring engine. "
    "Paper portfolio and optimizer blocks track approval-only weight targets — not live execution."
)

ENGINE_RANKING_EXPLAINED: tuple[dict[str, str], ...] = (
    {
        "term": "Rank # | score",
        "detail": "Ordered by risk-adjusted 3–12m expected return (research-alpha scenario model).",
    },
    {
        "term": "Expected %",
        "detail": "Probability-weighted bull/base/bear (22% / 53% / 25%) minus drawdown-risk penalty.",
    },
    {
        "term": "PW return",
        "detail": "Raw probability-weighted scenario return before drawdown penalty (same bull/base/bear weights).",
    },
    {
        "term": "Current %",
        "detail": "Geoffrey Woo portfolio weight from config/gw_portfolio.yaml.",
    },
    {
        "term": "Signal families",
        "detail": "Active scoring sleeves with ≥3 pts: Manager, Catalyst, Portfolio Fit, Price Action, Option Tilt.",
    },
    {
        "term": "Engine rank score",
        "detail": "Legacy deterministic rank (composite score + managers + events) used for paper-trade gating until learning outcomes exist.",
    },
)


def enrich_engine_with_research_alpha(
    engine: dict[str, Any],
    research_alpha: dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach 3–12m scenario fields and methodology copy for the Engine tab."""
    engine = dict(engine)
    engine["methodology"] = ENGINE_RANKING_METHODOLOGY
    engine["ranking_explained"] = [dict(x) for x in ENGINE_RANKING_EXPLAINED]
    ra_by_sym = {
        str(r.get("symbol") or "").upper(): r
        for r in (research_alpha or {}).get("ranks") or []
        if r.get("symbol")
    }
    enriched: list[dict[str, Any]] = []
    for row in engine.get("ranked_candidates") or []:
        sym = str(row.get("symbol") or "").upper()
        merged = dict(row)
        ra = ra_by_sym.get(sym)
        if ra:
            merged.update(
                {
                    "bucket_label": ra.get("bucket_label"),
                    "risk_adjusted_return_pct": ra.get("risk_adjusted_return_pct"),
                    "expected_return_pct": ra.get("expected_return_pct"),
                    "probability_weighted_return_pct": ra.get("probability_weighted_return_pct"),
                    "scenario_returns_pct": ra.get("scenario_returns_pct"),
                    "verdict": ra.get("verdict"),
                    "company_score": ra.get("company_score"),
                    "signal_families": merged.get("signal_families") or row.get("signal_families"),
                }
            )
        enriched.append(merged)
    enriched.sort(
        key=lambda r: (
            r.get("risk_adjusted_return_pct") is not None,
            float(r.get("risk_adjusted_return_pct") or -999),
        ),
        reverse=True,
    )
    for i, row in enumerate(enriched, start=1):
        row["display_rank"] = i
    engine["ranked_candidates"] = enriched
    return engine


def build_engine_block(
    scores: list[SymbolScore],
    actions: list[TradeAction],
    gw: dict[str, float],
    risk: dict,
    today: str,
) -> dict[str, Any]:
    ranked = build_ranked_candidates(scores, gw, actions)
    allocations = build_optimizer_allocations(actions, ranked, risk)
    limits = risk.get("limits", {})
    return {
        "as_of": today,
        "version": ENGINE_VERSION,
        "universe": "equities_only",
        "session": "premarket",
        "horizons": ["3m", "6m", "12m"],
        "feature_count": 45,
        "mode": "approval_plus_paper",
        "live_order_execution": "disabled",
        "objective": "maximize_expected_3_12m_forward_return",
        "learning": {
            "status": "baseline_fallback",
            "minimum_required": 20,
            "outcome_count": 0,
            "message": "Insufficient completed 3-12 month outcomes; deterministic baseline remains primary.",
            "weight_adjustments": {},
        },
        "optimizer": {
            "type": "long_only_weight_optimizer",
            "objective": "maximize_expected_3_12m_forward_return",
            "allocation_count": len(allocations),
            "allocations": allocations,
            "estimated_turnover": limits.get("max_daily_turnover", 0.08),
            "hard_constraints": {
                "no_shorting": True,
                "live_order_execution": False,
                "max_single_name_weight": limits.get("max_single_name_weight", 0.15),
                "max_bucket_weight": limits.get("max_bucket_weight", 0.45),
                "max_daily_turnover": limits.get("max_daily_turnover", 0.08),
                "max_one_ticket_delta": limits.get("max_one_ticket_delta", 0.03),
                "earnings_blackout_days": limits.get("earnings_blackout_days", 2),
            },
        },
        "ranked_candidates": ranked,
    }


def build_paper_portfolio(
    actions: list[TradeAction],
    prices: dict[str, dict],
    approval_tickets: list[dict],
    today: str,
) -> dict[str, Any]:
    paper_trades: list[dict[str, Any]] = []
    for ticket in approval_tickets[:12]:
        sym = ticket["symbol"]
        px = prices.get(sym, {})
        paper_trades.append(
            {
                "paper_trade_id": hashlib.md5(f"paper:{sym}:{today}".encode()).hexdigest(),
                "ticket_id": ticket.get("ticket_id"),
                "symbol": sym,
                "trade_action": ticket.get("trade_action"),
                "status": "planned",
                "created_at": f"{today}T00:00:00Z",
                "fill_policy": "next_available_daily_close_proxy",
                "current_weight": ticket.get("current_weight"),
                "target_weight": ticket.get("target_weight"),
                "recommended_delta_weight": ticket.get("recommended_delta_weight"),
                "proxy_fill_price": px.get("last_price"),
            }
        )
    return {
        "as_of": today,
        "version": PAPER_VERSION,
        "mode": "paper_only",
        "live_order_execution": "disabled",
        "fill_policy": "next_available_daily_close_proxy",
        "metrics": {
            "status": "tracking",
            "paper_trade_count": len(paper_trades),
            "planned_count": len(paper_trades),
            "filled_proxy_count": 0,
            "completed_outcome_count": 0,
            "hit_rate": None,
            "max_drawdown": None,
            "missed_opportunity": None,
        },
        "paper_trades": paper_trades,
    }


def build_earnings_events(scores: list[SymbolScore], gw: dict[str, float], today: str) -> list[dict[str, Any]]:
    """News-derived earnings catalyst markers for owned GW names (top signals only)."""
    candidates: list[SymbolScore] = []
    for s in scores:
        if s.symbol not in gw:
            continue
        if "earnings_revision" not in s.event_types:
            continue
        if s.news_count < 1:
            continue
        candidates.append(s)
    candidates.sort(key=lambda s: (-s.news_count, -s.portfolio_weight, s.symbol))
    events: list[dict[str, Any]] = []
    for s in candidates[:2]:
        events.append(
            {
                "event_id": hashlib.md5(f"earn:{s.symbol}:{today}".encode()).hexdigest(),
                "symbol": s.symbol,
                "event_type": "earnings_catalyst",
                "title": f"{s.symbol} earnings or guidance catalyst in news tape",
                "event_date": today,
                "days_until": 0,
                "status": "detected",
                "source": "news",
                "confirmed_or_estimated": "estimated",
                "confidence": 0.45,
                "risk_window": "blackout",
                "catalyst_types": s.event_types[:3],
                "last_checked_at": f"{today}T00:00:00Z",
            }
        )
    return events


def count_confirmed_cards(scores: list[SymbolScore], watchlist: set[str], min_families: int = 2) -> int:
    """Cards on the public watchlist with independent signal-family confirmation."""
    return sum(
        1
        for score in scores
        if score.symbol in watchlist
        and score.signal_family_count >= min_families
        and (score.manager_count >= 1 or score.portfolio_weight > 0)
    )


def count_priced_symbols(symbols: set[str], prices: dict[str, dict]) -> int:
    price_fields = ("last_price", "price", "current_price", "latest_report_price")
    return sum(
        1
        for sym in symbols
        if any(prices.get(sym, {}).get(field) is not None for field in price_fields)
    )


def build_calendars(
    manager_payloads: list[dict],
    earnings_events: list[dict],
    today: str,
) -> dict[str, Any]:
    cycle = current_13f_cycle(date.fromisoformat(today))
    deadline = _parse_day(cycle["deadline"])
    manager_rows: list[dict[str, Any]] = []
    filed = 0
    pending = 0
    for m in manager_payloads:
        latest_report = m.get("latest_report_date") or ""
        status = "filed" if latest_report >= cycle["quarter_end"] else "pending"
        if status == "filed":
            filed += 1
        else:
            pending += 1
        manager_rows.append(
            {
                "manager_key": m.get("manager_key"),
                "manager_name": m.get("manager_name"),
                "quarter_end": cycle["quarter_end"],
                "deadline": cycle["deadline"],
                "filing_season_start": cycle["filing_season_start"],
                "followup_end": cycle["followup_end"],
                "days_until_deadline": max(0, (deadline - date.fromisoformat(today)).days),
                "latest_filing_date": m.get("latest_filing_date"),
                "latest_report_date": m.get("latest_report_date"),
                "status": status,
            }
        )
    estimated = sum(1 for e in earnings_events if e.get("confirmed_or_estimated") == "estimated")
    confirmed = len(earnings_events) - estimated
    return {
        "as_of": today,
        "version": CALENDAR_VERSION,
        "earnings": {
            "event_count": len(earnings_events),
            "confirmed_count": confirmed,
            "estimated_count": estimated,
            "missing_confidence_count": 0,
            "source_quality": "ok" if earnings_events else "limited",
            "policy": "Manual dates are canonical; SEC/result markers and news-derived events enrich risk windows.",
            "events": earnings_events,
        },
        "filings_13f": {
            "manager_count": len(managers()),
            "filed_count": filed,
            "pending_count": pending,
            "late_count": 0,
            "current_cycle": cycle,
            "managers": manager_rows,
            "rule": "Form 13F is due within 45 days after each calendar quarter end; weekend/holiday deadlines move to the next NYSE business day.",
            "rule_source": "https://www.sec.gov/divisions/investment/13ffaq.htm",
        },
    }


def build_audit_block(
    engine: dict[str, Any],
    paper: dict[str, Any],
    calendars: dict[str, Any],
    data_health_sources: list[dict],
    decision_cards: list[dict],
    today: str,
) -> dict[str, Any]:
    earnings = calendars.get("earnings", {})
    filings = calendars.get("filings_13f", {})
    cycle = filings.get("current_cycle", {})
    paper_count = paper.get("metrics", {}).get("paper_trade_count", 0)
    ranked_count = len(engine.get("ranked_candidates", []))
    learning = engine.get("learning", {})
    return {
        "as_of": today,
        "version": AUDIT_VERSION,
        "overall_status": "attention" if learning.get("status") == "baseline_fallback" else "ok",
        "session": "premarket",
        "engine_version": ENGINE_VERSION,
        "methodology_version": "2026-05-live-assistant-v1",
        "engine_health": {
            "status": "ok",
            "mode": engine.get("mode"),
            "objective": engine.get("objective"),
            "learning_status": learning.get("status"),
            "feature_count": engine.get("feature_count", 45),
            "ranked_candidate_count": ranked_count,
            "paper_trade_count": paper_count,
            "live_order_execution": engine.get("live_order_execution"),
        },
        "calendar_health": {
            "status": "ok" if cycle else "unknown",
            "filing_cycle": cycle.get("label"),
            "filing_deadline": cycle.get("deadline"),
            "earnings_event_count": earnings.get("event_count", 0),
            "earnings_source_quality": earnings.get("source_quality", "unknown"),
            "filing_late_count": filings.get("late_count", 0),
        },
        "source_freshness": data_health_sources,
        "data_gaps": [
            {
                "area": "engine",
                "label": "Learning reranker",
                "status": learning.get("status", "unknown"),
                "detail": learning.get("message", "Learning layer unavailable."),
            }
        ]
        if learning.get("status") == "baseline_fallback"
        else [],
        "schedule_health": {
            "status": "configured",
            "current_run_kind": "premarket",
            "deferred_publication_policy": "Do not publish if failed broker sync would shrink the public portfolio snapshot.",
            "expected_runs": [
                {"kind": "premarket", "cadence": "8:00 AM ET on NYSE trading days"},
                {"kind": "postmarket", "cadence": "4:30 PM ET on NYSE trading days"},
                {"kind": "weekly", "cadence": "Sunday morning ET"},
            ],
        },
        "privacy_scan": {"status": "required_after_build", "scope": "public web assets"},
    }


def build_methodology_current_run(
    decision_cards: list[dict],
    approval_tickets: list[dict],
    data_health_sources: list[dict],
) -> dict[str, Any]:
    confirmed = sum(1 for c in decision_cards if (c.get("signal_family_count") or 0) >= 2)
    return {
        "confirmed_card_count": confirmed,
        "open_approval_ticket_count": len(approval_tickets),
        "source_statuses": data_health_sources,
    }
