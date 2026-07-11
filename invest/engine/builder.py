from __future__ import annotations

import json
import math
import numbers
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from invest.config import DATA_DIR, PUBLIC_DATA, bucket_for, managers
from invest.carver import build_carver_block
from invest.brief import build_brief_payload, build_flow_payload
from invest.engine.carver_sizing import apply_carver_sizing
from invest.env import load_env
from invest.external_signals import (
    external_signals_data_health_row,
    resolve_external_signals_block,
    sentiment_map_from_block,
)
from invest.engine.flow_portfolio import build_flow_signal_portfolio, flow_universe_symbols
from invest.finra_flow import build_institutional_flow_block
from invest.freshness import build_freshness_contract
from invest.io import atomic_write_json
from invest.portfolio_allocation import (
    append_flow_sleeve_backtest,
    append_portfolio_ii_strategy,
    build_market_overview_block,
    build_portfolio_allocation_block,
)
from invest.positions import load_portfolio_snapshot
from invest.engine.run_profile import run_profile
from invest.engine.state import (
    cached_manager_data,
    cached_news_items,
    cached_study_ideas,
    cached_weekly_as_of,
    save_cache,
)
from invest.engine.consensus import ManagerHolding, SymbolConsensus, build_consensus
from invest.engine.scoring import SymbolScore, score_symbol
from invest.engine.sizing import (
    BUCKET_FALSIFIERS,
    BUCKET_RISKS,
    TradeAction,
    apply_turnover_cap,
    enrich_action_row,
    propose_action,
)
from invest.engine.benchmark import BENCHMARK_ETFS, build_portfolio_benchmark
from invest.engine.commodity_cycle import build_commodity_cycle_block, commodity_proxy_symbols
from invest.engine.macro import build_macro_block, macro_symbols
from invest.engine.ideas import build_study_ideas
from invest.engine.manager_enrich import (
    build_focus_manager_groups,
    enrich_manager_payload,
    watchlist_symbols,
)
from invest.engine.methodology import build_methodology_block
from invest.quant.builder import (
    build_quant_block,
    cached_quant_block,
    enrich_quant_with_institutional_flow,
)
from invest.engine.research_alpha import build_research_alpha_block
from invest.engine.portfolio_construction import build_portfolio_construction_block
from invest.thesis_buckets import thesis_bucket_taxonomy
from invest.engine.risk_model import build_factor_risk_model
from invest.engine.trading_engine import (
    build_audit_block,
    build_calendars,
    build_earnings_events,
    build_engine_block,
    enrich_engine_with_research_alpha,
    build_paper_portfolio,
    count_priced_symbols,
)
from invest.insider_edgar import build_insider_transactions_block
from invest.prices import fetch_prices, resolve_symbol
from invest.sec_edgar import aggregate_holdings, latest_13f, option_exposure_by_cusip, parse_info_table

ROOT = Path(__file__).resolve().parent.parent.parent


def load_risk() -> dict:
    with open(ROOT / "config" / "risk.yaml") as f:
        return yaml.safe_load(f)


def _optimizer_override_stats(
    model_weights: dict[str, float],
    optimizer: dict[str, Any] | None,
) -> dict[str, Any]:
    optimized = (optimizer or {}).get("optimized_weights") or {}
    symbols = sorted({str(s).upper() for s in model_weights} | {str(s).upper() for s in optimized})
    overrides: list[dict[str, Any]] = []
    for sym in symbols:
        model_w = float(model_weights.get(sym) or 0.0)
        opt_w = float(optimized.get(sym) or 0.0)
        delta = round(opt_w - model_w, 6)
        if abs(delta) < 0.0005:
            continue
        overrides.append(
            {
                "symbol": sym,
                "model_weight": round(model_w, 6),
                "optimized_weight": round(opt_w, 6),
                "delta_weight": delta,
            }
        )
    overrides.sort(key=lambda row: abs(float(row["delta_weight"])), reverse=True)
    gap = sum(abs(float(row["delta_weight"])) for row in overrides)
    return {
        "override_count": len(overrides),
        "total_absolute_gap_weight": round(gap, 6),
        "mean_absolute_gap_weight": round(gap / max(len(overrides), 1), 6),
        "top_overrides": overrides[:10],
        "interpretation": (
            "Gap between deployed model book and factor-constrained optimizer targets; "
            "large gaps mean the optimizer is overriding Carver/deploy weights for factor budget or return."
        ),
    }


def _build_symbol_scores(
    symbols: list[str],
    *,
    consensus: dict,
    gw: dict[str, float],
    prices: dict,
    news: dict,
    risk: dict,
    sentiment_map: dict[str, float],
) -> list[SymbolScore]:
    scores: list[SymbolScore] = []
    for sym in symbols:
        c = consensus.get(sym)
        px = prices.get(sym, {})
        nc, important_nc, events = news.get(sym, (0, 0, []))
        scores.append(
            score_symbol(
                sym,
                c,
                gw.get(sym, 0.0),
                px.get("five_day_pct"),
                px.get("last_price"),
                nc,
                events,
                risk,
                important_news_count=important_nc,
                alpha_news_sentiment=sentiment_map.get(sym.upper()),
            )
        )
    scores.sort(key=lambda s: s.score, reverse=True)
    return scores


def _build_actions_from_scores(
    scores: list[SymbolScore],
    *,
    gw: dict[str, float],
    consensus: dict,
    prices: dict,
    risk: dict,
) -> list[TradeAction]:
    actions: list[TradeAction] = []
    for s in scores:
        act = propose_action(s, risk)
        if act:
            actions.append(act)
    actions = apply_turnover_cap(actions, risk["limits"]["max_daily_turnover"])
    contrib_map = {}
    for sym, w in gw.items():
        px = prices.get(sym, {})
        five_d = px.get("five_day_pct")
        if five_d is not None:
            contrib_map[sym] = round(w * five_d / 100.0 * 100, 2)
    for a in actions:
        a.contribution_pct = contrib_map.get(a.symbol)
        if a.symbol.upper() in consensus:
            a.peer_avg_weight = consensus[a.symbol.upper()].peer_avg_weight
    return prioritize_actions(actions, gw, scores)


def prioritize_actions(actions: list[TradeAction], gw: dict[str, float], scores: list[SymbolScore]) -> list[TradeAction]:
    """Portfolio holdings first (especially put-heavy risk reviews), then starter adds."""
    gw_set = set(gw.keys())
    risk = [a for a in actions if a.symbol in gw_set and "put_heavy_13f" in a.risk_flags]
    owned = [a for a in actions if a.symbol in gw_set and a not in risk]
    adds = [a for a in actions if a.symbol not in gw_set]

    def sort_key(a: TradeAction) -> tuple:
        return (-abs(a.recommended_delta_weight), -a.priority)

    risk.sort(key=sort_key)
    owned.sort(key=sort_key)
    adds.sort(key=sort_key)
    merged = risk + owned + adds
    seen = set()
    out = []
    for a in merged:
        if a.symbol in seen:
            continue
        seen.add(a.symbol)
        out.append(a)
        if len(out) >= 10:
            break
    return out


def fetch_all_managers(gw: dict[str, float], tier_filter: set[str] | None = None) -> tuple[list[dict], list[ManagerHolding]]:
    manager_payloads: list[dict] = []
    flat_holdings: list[ManagerHolding] = []
    for manager_cfg in managers():
        if tier_filter and manager_cfg["key"] not in tier_filter:
            continue
        cik = manager_cfg.get("cik")
        if not cik:
            continue
        print(f"  13F: {manager_cfg['name']}")
        filing = latest_13f(str(cik))
        if not filing:
            continue
        time.sleep(0.15)
        rows = parse_info_table(filing.info_table_url)
        opts = option_exposure_by_cusip(rows)
        aggregated = aggregate_holdings(rows, long_only=True)
        positions = []
        for row in aggregated:
            symbol = resolve_symbol(row["issuer"], row["cusip"], gw)
            cusip_opts = opts.get(row["cusip"], {"put": 0.0, "call": 0.0})
            positions.append(
                {
                    "rank": row["rank"],
                    "symbol": symbol,
                    "issuer": row["issuer"],
                    "fund_weight": row["fund_weight"],
                    "bucket": bucket_for(symbol, row["issuer"]),
                    "portfolio_weight": gw.get(symbol or "", 0.0),
                    "latest_report_price": (row["value"] * 1000.0 / row["shares"]) if row["shares"] else None,
                    "reported_amount": row["value"] * 1000.0,
                    "source": "public_13f",
                }
            )
            flat_holdings.append(
                ManagerHolding(
                    manager_key=manager_cfg["key"],
                    manager_name=manager_cfg["name"],
                    manager_tier=manager_cfg.get("tier", "tier_1"),
                    symbol=symbol,
                    issuer=row["issuer"],
                    fund_weight=row["fund_weight"],
                    long_value=row["value"],
                    put_value=cusip_opts.get("put", 0.0),
                    call_value=cusip_opts.get("call", 0.0),
                    rank=row["rank"],
                    filing_url=filing.url,
                    filing_date=filing.filing_date,
                    report_date=filing.report_date,
                )
            )
        manager_payloads.append(
            {
                "manager_key": manager_cfg["key"],
                "manager_name": manager_cfg["name"],
                "manager_tier": manager_cfg.get("tier", "tier_1"),
                "manager_group": manager_cfg.get("group", "focus"),
                "accession_number": filing.accession_number,
                "filing_url": filing.url,
                "latest_filing_date": filing.filing_date,
                "latest_report_date": filing.report_date,
                "position_count": len(positions),
                "resolved_position_count": sum(1 for p in positions if p.get("symbol")),
                "positions": positions,
                "top_positions": positions[:10],
                "status": "ok",
            }
        )
    return manager_payloads, flat_holdings


def classify_news_title(title: str) -> str:
    t = title.lower()
    if any(w in t for w in ("contract", "deal", "partnership", "wins")):
        return "contract_win"
    if any(w in t for w in ("capex", "spending", "investment", "build")):
        return "capex_signal"
    if any(w in t for w in ("earnings", "revenue", "guidance", "beat", "miss")):
        return "earnings_revision"
    if any(w in t for w in ("supply", "shortage", "constraint")):
        return "supply_constraint"
    if any(w in t for w in ("valuation", "downgrade", "upgrade")):
        return "valuation_reset"
    return "general_news"


def _normalize_news_title(title: str) -> str:
    head = title.split(" - ", 1)[0].strip().lower()
    return re.sub(r"[^a-z0-9]+", " ", head).strip()


def _news_match_keys(symbol: str) -> tuple[str, ...]:
    sym = symbol.upper()
    aliases: dict[str, tuple[str, ...]] = {
        "GOOG": ("GOOG", "GOOGL", "ALPHABET", "GOOGLE"),
        "GOOGL": ("GOOG", "GOOGL", "ALPHABET", "GOOGLE"),
        "META": ("META", "FACEBOOK"),
        "NVDA": ("NVDA", "NVIDIA"),
        "MU": ("MICRON", "MU"),
        "TSM": ("TSM", "TAIWAN SEMICON"),
        "AVGO": ("AVGO", "BROADCOM"),
        "AMZN": ("AMZN", "AMAZON"),
        "MSFT": ("MSFT", "MICROSOFT"),
        "AAPL": ("AAPL", "APPLE"),
        "CRWV": ("CRWV", "COREWEAVE"),
        "BE": ("BLOOM ENERGY",),
        "CORZ": ("CORZ", "CORE SCIENTIFIC"),
        "CRWD": ("CRWD", "CROWDSTRIKE"),
        "ANET": ("ANET", "ARISTA"),
        "MRVL": ("MRVL", "MARVELL"),
        "SHOP": ("SHOP", "SHOPIFY"),
        "VRT": ("VRT", "VERTIV"),
        "HOOD": ("HOOD", "ROBINHOOD"),
        "ETN": ("ETN", "EATON"),
        "CEG": ("CEG", "CONSTELLATION ENERGY"),
        "ASML": ("ASML",),
    }
    keys = aliases.get(sym, (sym,))
    if len(sym) < 4:
        keys = tuple(k for k in keys if k != sym or len(k) >= 4)
    return keys or (sym,)


def _title_hits_symbol(title: str, symbol: str) -> bool:
    t = title.upper()
    return any(re.search(rf"\b{re.escape(k)}\b", t) for k in _news_match_keys(symbol))


BUCKET_NEWS_QUERIES: dict[str, tuple[str, ...]] = {
    "ai_platforms": (
        "Google Amazon Meta Microsoft Apple AI capex",
        "frontier AI platform hyperscaler spending",
    ),
    "semis_ai_hardware": (
        "HBM supply constraint Micron Nvidia AI semiconductor",
        "AI chip networking Broadcom Marvell Arista ASML",
    ),
    "ai_software": (
        "CrowdStrike Shopify AI software cybersecurity",
    ),
    "ai_datacenter_compute": (
        "CoreWeave AI infrastructure GPU cloud datacenter",
        "Core Scientific neocloud AI hosting",
    ),
    "ai_power_infrastructure": (
        "Vertiv Eaton grid equipment data center power infrastructure",
        "AI data center power thermal cooling grid equipment",
    ),
    "ai_utilities_generation": (
        "Constellation Energy nuclear utility AI data center power",
        "utility rate base AI load power generation contracts",
    ),
    "ai_energy_services": (
        "oilfield services copper mining AI infrastructure buildout",
        "energy services commodity demand data center construction",
    ),
    "ai_financials": (
        "Robinhood fintech AI trading platform",
    ),
}


def _rss_items_for_query(query: str, days: int = 7) -> list[ET.Element]:
    from urllib.parse import quote_plus

    import requests

    q = quote_plus(f"{query} when:{days}d")
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
    resp = requests.get(url, headers={"User-Agent": "ThelmaFinance contact@example.com"}, timeout=15)
    if resp.status_code != 200:
        return []
    root = ET.fromstring(resp.content)
    channel = root.find("channel")
    return channel.findall("item") if channel is not None else []


def fetch_news_counts(symbols: list[str]) -> dict[str, tuple[int, int, list[str]]]:
    """Thematic Google News RSS hits tagged to symbols (7-day window, deduped).

    Returns per symbol: (total_headlines, important_headlines, event_type_tags).
    Important = classified catalyst (not general_news).
    """
    from email.utils import parsedate_to_datetime
    from datetime import timedelta

    out: dict[str, tuple[int, int, list[str]]] = {s: (0, 0, []) for s in symbols}
    counts = {s: 0 for s in symbols}
    important = {s: 0 for s in symbols}
    events_by_sym: dict[str, list[str]] = {s: [] for s in symbols}
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    seen_titles: set[str] = set()

    queries: set[str] = set()
    for sym in symbols:
        bucket = bucket_for(sym)
        for query in BUCKET_NEWS_QUERIES.get(bucket, ()):
            queries.add(query)
    if not queries:
        queries.add("AI infrastructure stocks earnings")

    for query in sorted(queries):
        try:
            for item in _rss_items_for_query(query):
                title = (item.findtext("title") or "").strip()
                if not title:
                    continue
                norm = _normalize_news_title(title)
                if not norm or norm in seen_titles:
                    continue
                pub_raw = item.findtext("pubDate")
                if pub_raw:
                    try:
                        pub = parsedate_to_datetime(pub_raw)
                        if pub.tzinfo is None:
                            pub = pub.replace(tzinfo=timezone.utc)
                        if pub < cutoff:
                            continue
                    except Exception:
                        pass
                hit_symbols = [sym for sym in symbols if _title_hits_symbol(title, sym)]
                if not hit_symbols:
                    continue
                seen_titles.add(norm)
                et = classify_news_title(title)
                for sym in hit_symbols:
                    counts[sym] += 1
                    if et != "general_news":
                        important[sym] += 1
                    if et not in events_by_sym[sym]:
                        events_by_sym[sym].append(et)
            time.sleep(0.2)
        except Exception:
            continue

    for sym in symbols:
        if counts[sym] > 0:
            out[sym] = (counts[sym], important[sym], events_by_sym[sym][:4])
            continue
        try:
            for item in _rss_items_for_query(f'"{sym}" stock', days=3):
                title = (item.findtext("title") or "").strip()
                if not title or not _title_hits_symbol(title, sym):
                    continue
                norm = _normalize_news_title(title)
                if not norm or norm in seen_titles:
                    continue
                pub_raw = item.findtext("pubDate")
                if pub_raw:
                    try:
                        pub = parsedate_to_datetime(pub_raw)
                        if pub.tzinfo is None:
                            pub = pub.replace(tzinfo=timezone.utc)
                        if pub < cutoff:
                            continue
                    except Exception:
                        pass
                seen_titles.add(norm)
                et = classify_news_title(title)
                counts[sym] += 1
                if et != "general_news":
                    important[sym] += 1
                if et not in events_by_sym[sym]:
                    events_by_sym[sym].append(et)
            out[sym] = (counts[sym], important[sym], events_by_sym[sym][:4])
            time.sleep(0.15)
        except Exception:
            continue
    return out


def fetch_news_items(limit: int = 60, symbols: list[str] | None = None) -> list[dict[str, Any]]:
    """Classified headline feed for the News & Catalysts tab."""
    from email.utils import parsedate_to_datetime
    from datetime import timedelta

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    watch = symbols or list(load_portfolio_snapshot().weights.keys())
    queries: set[str] = set()
    for sym in watch:
        bucket = bucket_for(sym)
        for query in BUCKET_NEWS_QUERIES.get(bucket, ()):
            queries.add(query)
    for query in sorted(queries):
        try:
            for item in _rss_items_for_query(query):
                title = (item.findtext("title") or "").strip()
                if not title:
                    continue
                norm = _normalize_news_title(title)
                if not norm or norm in seen:
                    continue
                pub_raw = item.findtext("pubDate")
                published_at = None
                if pub_raw:
                    try:
                        pub = parsedate_to_datetime(pub_raw)
                        if pub.tzinfo is None:
                            pub = pub.replace(tzinfo=timezone.utc)
                        if pub < cutoff:
                            continue
                        published_at = pub.astimezone(timezone.utc).replace(microsecond=0).isoformat()
                    except Exception:
                        pass
                seen.add(norm)
                et = classify_news_title(title)
                link = item.findtext("link") or ""
                source = title.split(" - ")[-1].strip() if " - " in title else "Google News"
                items.append(
                    {
                        "title": title,
                        "summary": title,
                        "url": link,
                        "source": source,
                        "source_tier": "general",
                        "source_weight": 1.0,
                        "query": query,
                        "published_at": published_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                        "event_type": et,
                        "event_label": et.replace("_", " ").title(),
                        "event_weight": 4 if et != "general_news" else 1,
                        "event_score": 4.0 if et != "general_news" else 1.0,
                        "event_direction": "mixed",
                    }
                )
                if len(items) >= limit:
                    return items
            time.sleep(0.15)
        except Exception:
            continue
    return items


def build_live_payload(scope: str = "all", kind: str = "premarket") -> dict[str, Any]:
    load_env()
    profile = run_profile(kind)
    risk = load_risk()
    tier1 = set(risk.get("tier1_keys", []))
    portfolio = load_portfolio_snapshot()
    gw = portfolio.weights
    today = date.today().isoformat()
    configured_manager_count = len(managers())

    print(f"Run profile: {profile.kind} — {profile.description}")

    tier_filter = tier1 if scope == "tier1" else None
    manager_scope = "tier1" if tier_filter else "all"
    require_full_cache = scope == "all"

    if profile.refresh_13f:
        print(f"Fetching manager 13F filings ({manager_scope} refresh)...")
        manager_payloads, flat_holdings = fetch_all_managers(gw, tier_filter=tier_filter)
    else:
        cached = cached_manager_data(require_full=require_full_cache)
        if cached:
            manager_payloads, flat_holdings = cached
            print(f"Using cached 13F data ({len(manager_payloads)} managers, scope={manager_scope})")
        else:
            if require_full_cache:
                print("Cached 13F is tier1-only or incomplete — refreshing all managers...")
            else:
                print("No 13F cache — running SEC refresh...")
            manager_payloads, flat_holdings = fetch_all_managers(gw, tier_filter=tier_filter)

    consensus = build_consensus(flat_holdings, tier1)

    prior_payload: dict[str, Any] = {}
    try:
        prior_payload = json.loads((DATA_DIR / "latest.json").read_text())
    except Exception:
        prior_payload = {}

    institutional_flow: dict[str, Any] = {"status": "cached_missing"}
    if not profile.refresh_finra_flow and isinstance(prior_payload, dict):
        institutional_flow = prior_payload.get("institutional_flow") or institutional_flow

    flow_symbol_universe = flow_universe_symbols(institutional_flow)
    symbols = sorted(
        set(gw.keys())
        | set(consensus.keys())
        | set(flow_symbol_universe)
        | set(BENCHMARK_ETFS.values())
        | set(macro_symbols())
        | set(commodity_proxy_symbols())
    )
    print(f"Fetching prices for {len(symbols)} symbols...")
    prices = fetch_prices(symbols)

    if profile.refresh_finra_flow:
        provisional_watch = sorted(set(gw.keys()) | set(consensus.keys()) | set(flow_symbol_universe))
        try:
            institutional_flow = build_institutional_flow_block(
                provisional_watch,
                list(gw.keys()),
                prices,
                period_days=profile.finra_period_days,
            )
            flow_symbol_universe = flow_universe_symbols(institutional_flow)
            symbols = sorted(
                set(symbols)
                | set(flow_symbol_universe)
            )
            missing_prices = [s for s in flow_symbol_universe if s not in prices]
            if missing_prices:
                print(f"Fetching prices for {len(missing_prices)} flow-only symbols...")
                prices.update(fetch_prices(missing_prices))
        except Exception as exc:
            print(f"FINRA flow fetch failed (pre-score): {exc}")
            institutional_flow = {"status": "error", "reason": str(exc)}
    gw_priced = sum(1 for sym in gw if prices.get(sym, {}).get("last_price") is not None)
    print(f"  Prices: {gw_priced}/{len(gw)} GW symbols priced")
    if gw_priced == 0:
        print("  WARNING: no GW prices loaded — return proxies and flow enrichment will be empty")
    macro = build_macro_block(prices)
    news = fetch_news_counts(list(gw.keys()))

    external_signals = resolve_external_signals_block(
        profile,
        gw=gw,
        institutional_flow=institutional_flow,
        prior_payload=prior_payload,
    )
    sentiment_map = sentiment_map_from_block(external_signals)

    scores = _build_symbol_scores(
        symbols,
        consensus=consensus,
        gw=gw,
        prices=prices,
        news=news,
        risk=risk,
        sentiment_map=sentiment_map,
    )
    actions = _build_actions_from_scores(
        scores, gw=gw, consensus=consensus, prices=prices, risk=risk
    )

    by_bucket: dict[str, float] = {}
    for sym, w in gw.items():
        b = bucket_for(sym)
        by_bucket[b] = by_bucket.get(b, 0.0) + w

    portfolio_rows = [{"symbol": s, "weight": w, "bucket": bucket_for(s)} for s, w in sorted(gw.items(), key=lambda x: -x[1])]

    def consensus_row(c: SymbolConsensus) -> dict:
        return {
            "symbol": c.symbol,
            "bucket": c.bucket,
            "common_manager_count": c.common_manager_count,
            "common_managers": c.common_managers,
            "common_value": c.common_value,
            "put_manager_count": c.put_manager_count,
            "put_managers": c.put_managers,
            "put_value": c.put_value,
            "call_manager_count": c.call_manager_count,
            "call_managers": c.call_managers,
            "call_value": c.call_value,
            "consensus_score": c.consensus_score,
            "issuers": c.issuers,
        }

    top_consensus = sorted(consensus.values(), key=lambda c: c.consensus_score, reverse=True)[:20]

    action_queue = [enrich_action_row(a, today) for a in actions[:12]]

    approval_tickets = []
    for a in actions[:10]:
        sc = next((s for s in scores if s.symbol == a.symbol), None)
        approval_tickets.append(
            {
                "approval_required": True,
                "as_of": today,
                "bucket": a.bucket,
                "confidence": a.confidence,
                "constraint_notes": a.constraint_notes,
                "current_weight": a.current_weight,
                "evidence": {
                    "event_types": sc.event_types if sc else [],
                    "manager_count": a.manager_count,
                    "score": a.score,
                    "signal_family_count": a.signal_family_count,
                },
                "falsifier": BUCKET_FALSIFIERS.get(a.bucket, BUCKET_FALSIFIERS["unmapped"]),
                "post_action_weight": a.post_action_weight,
                "rationale": a.rationale,
                "recommended_delta_weight": a.recommended_delta_weight,
                "risk": BUCKET_RISKS.get(a.bucket, BUCKET_RISKS["unmapped"]),
                "risk_flags": a.risk_flags,
                "session": kind,
                "sizing_basis": "approval-only portfolio-weight target delta for the trade feed",
                "status": "open",
                "symbol": a.symbol,
                "target_weight": a.target_weight,
                "ticket_id": f"{a.symbol}-{today}".replace(" ", ""),
                "trade_action": a.trade_action,
                "trigger": "",
            }
        )

    recommended_moves = []
    for s in scores[:15]:
        if s.score < 25:
            continue
        posture = "Cautious" if s.put_heavy else ("Constructive" if s.portfolio_weight == 0 else "Hold")
        recommended_moves.append(
            {
                "symbol": s.symbol,
                "action": "Hold with risk budget" if s.put_heavy else ("Add starter" if s.portfolio_weight == 0 else "Hold"),
                "bucket": s.bucket,
                "bucket_weight": by_bucket.get(s.bucket, 0.0),
                "conviction": min(100, int(s.score * 1.5)),
                "event_score": s.event_score,
                "event_types": s.event_types,
                "falsifier": BUCKET_FALSIFIERS.get(s.bucket, BUCKET_FALSIFIERS["unmapped"]),
                "five_day_pct": s.five_day_pct,
                "last_price": s.last_price,
                "manager_count": s.manager_count,
                "news_count": s.news_count,
                "alpha_news_sentiment": s.alpha_news_sentiment,
                "portfolio_weight": s.portfolio_weight,
                "posture": posture,
                "rationale": next((a.rationale for a in actions if a.symbol == s.symbol), "Tracked by manager radar."),
                "risk": BUCKET_RISKS.get(s.bucket, BUCKET_RISKS["unmapped"]),
                "signal_families": s.signal_families,
                "signal_family_count": s.signal_family_count,
                "signal_score": s.score,
                "trigger": "Verify catalyst path and sizing versus focus-fund context.",
            }
        )

    decision_cards = []
    for s in scores[:20]:
        c = consensus.get(s.symbol)
        decision_cards.append(
            {
                "symbol": s.symbol,
                "bucket": s.bucket,
                "score": s.score,
                "score_components": s.score_components,
                "signal_families": s.signal_families,
                "signal_family_count": s.signal_family_count,
                "consensus_manager_count": s.manager_count,
                "consensus_managers": c.common_managers[:6] if c else [],
                "consensus_value": c.common_value if c else 0,
                "portfolio_weight": s.portfolio_weight,
                "five_day_pct": s.five_day_pct,
                "last_price": s.last_price,
                "news_count": s.news_count,
                "event_score": s.event_score,
                "alpha_news_sentiment": s.alpha_news_sentiment,
                "top_event_types": s.event_types,
                "put_value": c.put_value if c else 0,
                "call_value": c.call_value if c else 0,
                "candidate": "study candidate",
                "risk": "high" if s.put_heavy else "medium",
                "falsifier": BUCKET_FALSIFIERS.get(s.bucket, BUCKET_FALSIFIERS["unmapped"]),
                "counterargument": BUCKET_RISKS.get(s.bucket, BUCKET_RISKS["unmapped"]),
            }
        )

    exposure_gaps = []
    for s in scores:
        if s.symbol not in gw and s.symbol not in {a.symbol for a in actions}:
            continue
        if s.portfolio_weight == 0 and s.peer_avg_weight > 0.01:
            exposure_gaps.append(
                {
                    "symbol": s.symbol,
                    "bucket": s.bucket,
                    "portfolio_weight": s.portfolio_weight,
                    "peer_avg_weight": s.peer_avg_weight,
                    "type": "underweight",
                    "priority": int(min(99, s.score)),
                    "score": s.score,
                    "signal_family_count": s.signal_family_count,
                    "reason": "Focus-manager weight exceeds portfolio weight.",
                    "action": "Review starter sizing and entry discipline.",
                    "risk_flags": ["put_heavy_13f"] if s.put_heavy else [],
                }
            )
        elif s.put_heavy and s.portfolio_weight > 0:
            exposure_gaps.append(
                {
                    "symbol": s.symbol,
                    "bucket": s.bucket,
                    "portfolio_weight": s.portfolio_weight,
                    "peer_avg_weight": s.peer_avg_weight,
                    "type": "risk_review",
                    "priority": 95,
                    "score": s.score,
                    "signal_family_count": s.signal_family_count,
                    "reason": "Owned position has a risk catalyst or put-heavy 13F signal.",
                    "action": "Re-underwrite sizing, hedge need, and falsifier before adding exposure.",
                    "risk_flags": ["put_heavy_13f"],
                }
            )

    watchlist = watchlist_symbols(gw, scores)
    insider_symbols = sorted(set(gw.keys()) | set(watchlist) | {s.symbol for s in scores[:40]})
    try:
        print(f"Fetching SEC Form 4 insider trades for {min(len(insider_symbols), 60)} symbols...")
        insider_trading = build_insider_transactions_block(
            insider_symbols,
            prices=prices,
            as_of=today,
            lookback_days=120,
            max_symbols=60,
            filings_per_symbol=4,
            max_transactions=80,
        )
    except Exception as exc:
        print(f"SEC Form 4 insider fetch failed: {exc}")
        insider_trading = dict(prior_payload.get("insider_trading") or {})
        if insider_trading:
            insider_trading["status"] = "partial"
            insider_trading["reason"] = f"SEC Form 4 refresh failed, using latest cache: {exc}"
        else:
            insider_trading = {"status": "partial", "reason": str(exc), "transactions": [], "by_symbol": []}
    manager_payloads = [
        enrich_manager_payload(m, gw=gw, watchlist=watchlist, prices=prices) for m in manager_payloads
    ]
    focus_manager_groups = build_focus_manager_groups(manager_payloads)

    portfolio_benchmark = build_portfolio_benchmark(
        gw, prices, manager_payloads, tier1, action_queue, sorted(exposure_gaps, key=lambda g: -g["priority"])[:15]
    )

    print("Fetching news headlines...")
    if profile.fetch_news_headlines:
        news_items = fetch_news_items(limit=profile.news_headline_limit, symbols=list(gw.keys()))
    else:
        news_items = cached_news_items()
        if news_items:
            print(f"Using cached news feed ({len(news_items)} headlines)")
        else:
            news_items = []
    pricing_universe = watchlist | set(gw.keys()) | set(macro_symbols())
    priced_count = count_priced_symbols(pricing_universe, prices)

    rebuilt_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    manager_total = len(managers())
    news_query_count = len({q for sym in gw for q in BUCKET_NEWS_QUERIES.get(bucket_for(sym), ())})
    earnings_events = build_earnings_events(scores, gw, today)
    if profile.rebuild_calendars:
        calendars = build_calendars(manager_payloads, earnings_events, today)
    else:
        calendars = {}
        try:
            prior = json.loads((DATA_DIR / "latest.json").read_text())
            calendars = prior.get("calendars") or {}
        except Exception:
            calendars = build_calendars(manager_payloads, earnings_events, today)
    engine = build_engine_block(scores, actions, gw, risk, today)
    paper_portfolio = build_paper_portfolio(actions, prices, approval_tickets, today)
    methodology = build_methodology_block(
        scores=scores,
        actions=actions,
        approval_tickets=approval_tickets,
        risk=risk,
        gw=gw,
        manager_count=manager_total,
        managers_refreshed=len(manager_payloads),
        news_count=len(news_items),
        priced_count=priced_count,
        earnings_count=len(earnings_events),
        news_query_count=news_query_count,
        session=kind,
        rebuilt_at=rebuilt_at,
        portfolio_source=portfolio.source,
        portfolio_detail=portfolio.detail,
    )
    data_health_sources = list(methodology["current_run"]["source_statuses"])
    if external_signals.get("source_statuses") or external_signals.get("status"):
        data_health_sources.append(external_signals_data_health_row(external_signals))
    if isinstance(insider_trading, dict):
        insider_status = str(insider_trading.get("status") or "partial")
        checked_form4 = int(insider_trading.get("checked_symbol_count") or 0)
        requested_form4 = int(insider_trading.get("requested_symbol_count") or 0)
        form4_transactions = int(insider_trading.get("transaction_count") or 0)
        if requested_form4 and checked_form4 >= requested_form4 and form4_transactions:
            insider_status = "ok"
        data_health_sources.append(
            {
                "label": "SEC Form 4 insider trades",
                "source": "sec_form4",
                "status": insider_status,
                "detail": insider_trading.get("summary")
                or insider_trading.get("reason")
                or (
                    f"{insider_trading.get('checked_symbol_count', 0)}/"
                    f"{insider_trading.get('requested_symbol_count', 0)} symbols checked; "
                    f"{insider_trading.get('transaction_count', 0)} recent transactions."
                ),
            }
        )
    audit = build_audit_block(engine, paper_portfolio, calendars, data_health_sources, decision_cards, today)
    if external_signals.get("status") == "limited":
        audit.setdefault("data_gaps", []).append(
            {
                "area": "external_signals",
                "label": "External signal feeds",
                "status": "limited",
                "detail": external_signals.get("summary")
                or "Alpha Vantage or other external providers returned limited data.",
            }
        )
        audit["overall_status"] = "attention"
    confirmed_cards = methodology["current_run"]["confirmed_card_count"]
    if profile.rebuild_study_ideas:
        study_ideas = build_study_ideas(
            scores,
            consensus,
            flat_holdings,
            actions,
            gw,
            macro["regime"],
            limit=profile.study_ideas_limit,
            include_research_questions=profile.include_research_questions,
        )
        weekly_as_of = today
    else:
        study_ideas = cached_study_ideas()
        weekly_as_of = cached_weekly_as_of()
        if study_ideas:
            print(f"Using cached study queue ({len(study_ideas)} ideas)")
        else:
            study_ideas = []
            weekly_as_of = None

    if profile.refresh_13f or profile.rebuild_study_ideas:
        save_cache(
            kind=kind,
            manager_payloads=manager_payloads,
            flat_holdings=flat_holdings,
            study_ideas=study_ideas if profile.rebuild_study_ideas else None,
            news_items=news_items if profile.fetch_news_headlines else None,
            manager_scope=manager_scope,
        )
    elif not cached_manager_data(require_full=require_full_cache):
        save_cache(
            kind=kind,
            manager_payloads=manager_payloads,
            flat_holdings=flat_holdings,
            manager_scope=manager_scope,
        )

    if profile.refresh_finra_flow:
        if institutional_flow.get("status") != "ok":
            try:
                institutional_flow = build_institutional_flow_block(
                    list(watchlist),
                    list(gw.keys()),
                    prices,
                    period_days=profile.finra_period_days,
                )
            except Exception as exc:
                print(f"FINRA flow fetch failed: {exc}")
                institutional_flow = {"status": "error", "reason": str(exc)}
        else:
            print("Using FINRA flow fetched before scoring (watchlist + flow universe)")
    elif institutional_flow.get("status") == "cached_missing":
        institutional_flow = prior_payload.get("institutional_flow") or {"status": "skipped"}

    flat_prices = {
        sym: float(px["last_price"])
        for sym, px in prices.items()
        if isinstance(px, dict) and px.get("last_price") is not None
    }
    if profile.refresh_portfolio_allocation:
        try:
            include_backtests = profile.portfolio_allocation_full or profile.refresh_portfolio_allocation
            # Risk rows must exist for every selectable portfolio (the UI lets the
            # user pick any set), so compute them for all strategies, not just the
            # highlighted one — otherwise non-highlighted sets show "No risk rows".
            market_overview = build_market_overview_block(
                gw,
                flat_prices,
                include_backtests=True,
                compute_all_risks=True,
            )
            portfolio_allocation = build_portfolio_allocation_block(
                gw,
                flat_prices,
                full_strategies=profile.portfolio_allocation_full,
            )
        except Exception as exc:
            print(f"Market overview failed: {exc}")
            market_overview = {"status": "error", "reason": str(exc)}
            portfolio_allocation = {"status": "error", "reason": str(exc)}
    else:
        try:
            prior = json.loads((DATA_DIR / "latest.json").read_text())
            market_overview = prior.get("market_overview") or {"status": "cached_missing"}
            portfolio_allocation = prior.get("portfolio_allocation") or {"status": "cached_missing"}
        except Exception:
            market_overview = {"status": "skipped"}
            portfolio_allocation = {"status": "skipped"}

    if profile.refresh_quant:
        try:
            print("  Quant: factor scoring and regime analysis...")
            manager_symbols = sorted(
                {h.symbol.upper() for h in flat_holdings if getattr(h, "symbol", None)}
            )
            quant = build_quant_block(
                gw,
                watchlist,
                max_tickers=profile.quant_max_tickers,
                manager_symbols=manager_symbols,
                consensus_symbols=sorted(consensus.keys()),
            )
        except Exception as exc:
            print(f"Quant block failed: {exc}")
            quant = {"status": "error", "reason": str(exc)}
    else:
        quant = cached_quant_block()
        if quant.get("status") in (None, "cached_missing"):
            quant = {"status": "skipped", "reason": "Run weekly pipeline to refresh quant analysis."}

    if quant.get("status") == "ok":
        quant = enrich_quant_with_institutional_flow(quant, institutional_flow, prices=prices)
        market_overview = append_portfolio_ii_strategy(market_overview, quant, flat_prices)

    commodity_cycle = build_commodity_cycle_block(
        quant if isinstance(quant, dict) else {},
        prices,
        gw,
        today=today,
    )

    # Carver volatility-targeted / forecast / buffered sizing for the Add/Trim
    # cockpit. Mutates action_queue rows in place (shared with the benchmark
    # block) and syncs the same fields back onto the TradeAction objects so the
    # research-alpha view stays consistent.
    carver_sizing_summary: dict[str, Any] = {}
    try:
        carver_sizing_summary = apply_carver_sizing(
            action_queue,
            {s.symbol: s for s in scores},
            prices,
            quant if isinstance(quant, dict) else {},
            risk,
        )
        carver_by_sym = {str(r.get("symbol") or "").upper(): r for r in action_queue}
        for a in actions:
            r = carver_by_sym.get(a.symbol.upper())
            if r is None:
                continue
            a.recommended_delta_weight = r.get("recommended_delta_weight", a.recommended_delta_weight)
            a.target_weight = r.get("target_weight", a.target_weight)
            a.post_action_weight = r.get("post_action_weight", a.post_action_weight)
            a.trade_action = r.get("trade_action", a.trade_action)
    except Exception as exc:
        print(f"Carver sizing failed: {exc}")

    # Carver daily positions + market read (from robcarver17/reports).
    if profile.refresh_carver:
        try:
            print("  Carver: fetching live positions and building market read...")
            carver_block = build_carver_block()
        except Exception as exc:
            print(f"Carver positions failed: {exc}")
            carver_block = {"status": "error", "reason": str(exc)}
    else:
        try:
            prior_carver = json.loads((DATA_DIR / "latest.json").read_text())
            carver_block = prior_carver.get("carver") or {"status": "cached_missing"}
        except Exception:
            carver_block = {"status": "skipped"}
    if isinstance(carver_block, dict):
        carver_block["sizing"] = carver_sizing_summary

    flow_price_syms = flow_universe_symbols(institutional_flow)
    flow_missing_returns = [
        s
        for s in flow_price_syms
        if not (prices.get(s, {}).get("returns") or {}).get("1m")
        or not (prices.get(s, {}).get("returns") or {}).get("3m")
    ]
    if flow_missing_returns:
        print(f"Fetching prices for {len(flow_missing_returns)} flow symbols missing return proxies...")
        prices.update(fetch_prices(flow_missing_returns))

    flow_signal_portfolio = build_flow_signal_portfolio(
        scores=scores,
        actions=actions,
        consensus=consensus,
        institutional_flow=institutional_flow,
        gw=gw,
        prices=prices,
        max_positions=25,
        risk=risk,
    )

    if isinstance(market_overview, dict) and market_overview.get("status") == "ok":
        market_overview = append_flow_sleeve_backtest(market_overview, flow_signal_portfolio)

    research_alpha = build_research_alpha_block(
        scores=scores,
        gw=gw,
        consensus=consensus,
        actions=actions,
        prices=prices,
        macro=macro,
        quant=quant if isinstance(quant, dict) else {},
        calendars=calendars,
        risk=risk,
        today=today,
        learning=engine.get("learning"),
        paper_portfolio=paper_portfolio,
        portfolio_allocation=portfolio_allocation if isinstance(portfolio_allocation, dict) else None,
        market_overview=market_overview if isinstance(market_overview, dict) else None,
        flow_signal_portfolio=flow_signal_portfolio if isinstance(flow_signal_portfolio, dict) else None,
        institutional_flow=institutional_flow if isinstance(institutional_flow, dict) else None,
    )
    engine = enrich_engine_with_research_alpha(engine, research_alpha)
    alpha_model_rows = (research_alpha.get("model_targets") or {}).get("rows") or []
    alpha_model_weights = {
        str(row.get("symbol") or "").upper(): float(row.get("model_target_weight") or 0.0)
        for row in alpha_model_rows
        if row.get("symbol") and float(row.get("model_target_weight") or 0.0) > 0.0
    }
    risk_model = build_factor_risk_model(
        gw=alpha_model_weights,
        prices=prices,
        quant=quant if isinstance(quant, dict) else {},
        consensus=consensus,
        model_targets=research_alpha.get("model_targets"),
        flow_signal_portfolio=flow_signal_portfolio if isinstance(flow_signal_portfolio, dict) else None,
        portfolio_benchmark=portfolio_benchmark,
        today=today,
        benchmark_beta=0.0,
    )
    book_deployment = research_alpha.get("book_deployment") or {}
    invested_weight = round(
        float(book_deployment.get("invested_weight") or sum(alpha_model_weights.values())),
        6,
    )
    target_gross = float(book_deployment.get("target_gross_weight") or 1.0)
    risk_model["portfolio_basis"] = {
        "id": "research_alpha_3_12m",
        "label": "3–12m Alpha model portfolio",
        "source": "research_alpha.model_targets.rows[].model_target_weight",
        "position_count": len(alpha_model_weights),
        "invested_weight": invested_weight,
        "cash_weight": round(max(0.0, target_gross - invested_weight), 6),
        "target_gross_weight": target_gross,
        "book_deployment_mode": book_deployment.get("mode"),
        "live_gw_portfolio_used": False,
    }
    portfolio_construction = build_portfolio_construction_block(
        gw=alpha_model_weights,
        model_targets=research_alpha.get("model_targets"),
        risk_model=risk_model,
        quant=quant if isinstance(quant, dict) else {},
        prices=prices,
        risk=risk,
        today=today,
        portfolio_id="research_alpha_3_12m",
        portfolio_label="3–12m Alpha model portfolio",
    )
    risk_model["pre_trade_optimizer"] = portfolio_construction.get("optimizer") or risk_model.get("pre_trade_optimizer")
    override_stats = _optimizer_override_stats(
        alpha_model_weights,
        portfolio_construction.get("optimizer"),
    )
    if isinstance(research_alpha.get("book_deployment"), dict):
        research_alpha["book_deployment"]["optimizer_override"] = override_stats
    risk_model["portfolio_basis"]["optimizer_override"] = override_stats
    engine["portfolio_construction"] = portfolio_construction
    engine["learning"] = portfolio_construction.get("learning") or engine.get("learning")
    print(
        f"  Research alpha: {research_alpha['summary']['ranked_names']} ranks, "
        f"top {research_alpha['summary'].get('top_symbol')} "
        f"{research_alpha['summary'].get('top_risk_adjusted_return_pct')}%"
    )

    payload = {
        "as_of": today,
        "session": kind,
        "disclaimer": "Public weights, public filings, daily AI markets signals. Approval-only; no live order execution.",
        "private_data_redacted": True,
        "site": {
            "built_at": rebuilt_at,
            "domain": "localhost",
            "last_run_kind": kind,
            "name": "THELMA",
            "privacy": "public",
            "report_session": kind,
            "source_report": "live_pipeline",
            "data_mode": "live_public",
            "portfolio_feed": {
                "source": portfolio.source,
                "as_of": portfolio.as_of,
                "row_count": portfolio.row_count,
                "detail": portfolio.detail,
            },
            "stale_status": {"is_stale_at_build": False, "max_age_hours": 20},
            "workflow": "live",
        },
        "portfolio": {
            "display_name": "Geoffrey Woo Portfolio",
            "symbol_count": len(portfolio_rows),
            "position_count": len(portfolio_rows),
            "value_basis": "weights_only",
            "private_redacted": True,
            "by_symbol": portfolio_rows,
            "by_bucket": [{"bucket": b, "weight": w} for b, w in sorted(by_bucket.items(), key=lambda x: -x[1])],
        },
        "manager_radar": {
            "focus_managers": manager_payloads,
            "focus_manager_groups": focus_manager_groups,
            "manager_count": len(managers()),
            "stored_latest_count": len(manager_payloads),
            "top_consensus": [consensus_row(c) for c in top_consensus],
            "by_symbol": {c.symbol: consensus_row(c) for c in consensus.values()},
            "option_watch": [consensus_row(c) for c in top_consensus if c.put_value > 0][:15],
            "manager_status": [
                {
                    "manager_key": m["manager_key"],
                    "manager_name": m["manager_name"],
                    "report_date": m["latest_report_date"],
                    "filing_date": m["latest_filing_date"],
                    "form": "13F-HR",
                    "accession_number": m["accession_number"],
                    "url": m["filing_url"],
                }
                for m in manager_payloads
            ],
        },
        "portfolio_benchmark": portfolio_benchmark,
        "approval_tickets": approval_tickets,
        "recommended_moves": recommended_moves,
        "decision_cards": decision_cards,
        "signal_synthesis": {
            "confirmed_card_count": confirmed_cards,
            "regime": macro["regime"],
            "manager_coverage": {"manager_count": len(managers()), "stored_latest_count": len(manager_payloads)},
            "portfolio_context": {
                "display_name": "Geoffrey Woo Portfolio",
                "symbol_count": len(portfolio_rows),
                "position_count": len(portfolio_rows),
                "value_basis": "weights_only",
            },
            "dominant_families": methodology["current_run"]["dominant_signal_families"],
            "top_catalyst_symbols": [{"symbol": s.symbol, "event_score": s.event_score, "event_count": s.news_count} for s in scores[:5]],
        },
        "macro": macro,
        "data_health": {
            "recommendation_posture": methodology["current_run"]["recommendation_posture"],
            "weak_source_count": sum(
                1 for s in data_health_sources if str(s.get("status", "")).lower() not in ("ok",)
            ),
            "summary": methodology["summary"],
            "sources": data_health_sources,
        },
        "external_signals": external_signals,
        "methodology": methodology,
        "news": news_items,
        "ideas": study_ideas,
        "weekly_research": {
            "as_of": weekly_as_of or today,
            "ideas": study_ideas,
            "refreshed_on_daily": not profile.rebuild_study_ideas,
        },
        "earnings_events": earnings_events,
        "calendars": calendars,
        "audit": audit,
        "engine": engine,
        "thesis_buckets": thesis_bucket_taxonomy(),
        "research_alpha": research_alpha,
        "model_targets": research_alpha.get("model_targets"),
        "risk_model": risk_model,
        "portfolio_construction": portfolio_construction,
        "paper_portfolio": paper_portfolio,
        "institutional_flow": institutional_flow,
        "insider_trading": insider_trading,
        "flow_signal_portfolio": flow_signal_portfolio,
        "portfolio_allocation": portfolio_allocation,
        "market_overview": market_overview,
        "quant": quant,
        "commodity_cycle": commodity_cycle,
        "carver": carver_block,
        "product": {"name": "THELMA", "domain": "thelma.finance"},
        "transactions": insider_trading.get("transactions", []) if isinstance(insider_trading, dict) else [],
        "positions": {},
    }
    payload["freshness"] = build_freshness_contract(payload, source_rows=data_health_sources)
    return payload


def publish(payload: dict[str, Any]) -> Path:
    PUBLIC_DATA.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = _json_safe(payload)
    if not isinstance(payload.get("freshness"), dict):
        payload["freshness"] = build_freshness_contract(payload)
    for path in (PUBLIC_DATA / "latest.json", DATA_DIR / "latest.json"):
        atomic_write_json(path, payload, indent=2, allow_nan=False)
    brief = _json_safe(build_brief_payload(payload))
    for path in (PUBLIC_DATA / "brief.json", DATA_DIR / "brief.json"):
        atomic_write_json(path, brief, separators=(",", ":"), allow_nan=False)
    flow = _json_safe(build_flow_payload(payload))
    for path in (PUBLIC_DATA / "flow.json", DATA_DIR / "flow.json"):
        atomic_write_json(path, flow, separators=(",", ":"), allow_nan=False)
    from invest.agent_api import write_agent_api_artifacts

    write_agent_api_artifacts(payload)
    return PUBLIC_DATA / "latest.json"


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    if isinstance(value, numbers.Real) and not isinstance(value, bool) and not math.isfinite(float(value)):
        return None
    return value
