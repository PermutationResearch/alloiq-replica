#!/usr/bin/env python3
"""Rebuild research_alpha on an existing latest.json without a full pipeline run."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from invest.env import configure_runtime_environment

configure_runtime_environment()

import yaml

from invest.config import DATA_DIR, PUBLIC_DATA, ROOT
from invest.engine.consensus import SymbolConsensus
from invest.config import bucket_for, gw_weights
from invest.engine.research_alpha import AI_THESIS_BUCKETS, build_research_alpha_block
from invest.thesis_buckets import normalize_bucket, thesis_bucket_taxonomy
from invest.engine.portfolio_construction import build_portfolio_construction_block
from invest.engine.risk_model import build_factor_risk_model
from invest.engine.builder import _optimizer_override_stats, load_risk
from invest.portfolio_allocation import GW_PORTFOLIO_NAME, build_portfolio_allocation_block
from invest.prices import fetch_prices
from invest.engine.scoring import SymbolScore, score_symbol
from invest.engine.sizing import TradeAction
from invest.brief import build_flow_payload

ACTION_FIELDS = (
    "symbol",
    "bucket",
    "action",
    "trade_action",
    "current_weight",
    "target_weight",
    "post_action_weight",
    "recommended_delta_weight",
    "score",
    "confidence",
    "signal_family_count",
    "manager_count",
    "risk_flags",
    "constraint_notes",
    "rationale",
    "priority",
    "hedge_weight",
    "five_day_pct",
    "contribution_pct",
    "event_types",
    "peer_avg_weight",
)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def _card_to_score(card: dict) -> SymbolScore:
    comps = card.get("score_components") or {}
    symbol = str(card["symbol"]).upper()
    return SymbolScore(
        symbol=symbol,
        bucket=bucket_for(symbol),
        score=float(card.get("score") or 0),
        score_components={k: float(v) for k, v in comps.items()},
        signal_families=list(card.get("signal_families") or []),
        signal_family_count=int(card.get("signal_family_count") or 0),
        manager_count=int(card.get("consensus_manager_count") or 0),
        portfolio_weight=float(card.get("portfolio_weight") or 0),
        peer_avg_weight=0.0,
        five_day_pct=card.get("five_day_pct"),
        last_price=card.get("last_price"),
        put_heavy=float(card.get("put_value") or 0) > float(card.get("call_value") or 0),
        news_count=int(card.get("news_count") or 0),
        important_news_count=int(
            card.get("important_news_count")
            or len([e for e in (card.get("top_event_types") or []) if e != "general_news"])
        ),
        event_types=list(card.get("top_event_types") or []),
        event_score=float(card.get("event_score") or 0),
        alpha_news_sentiment=card.get("alpha_news_sentiment"),
    )


def _row_to_action(row: dict) -> TradeAction:
    kwargs = {k: row[k] for k in ACTION_FIELDS if k in row}
    kwargs.setdefault("current_weight", float(row.get("current_weight") or row.get("portfolio_weight") or 0))
    kwargs.setdefault("action", row.get("action") or "")
    kwargs.setdefault("reason", row.get("why") or row.get("rationale") or "")
    kwargs.setdefault("event_types", row.get("event_types") or [])
    kwargs.setdefault("peer_avg_weight", float(row.get("peer_avg_weight") or 0))
    return TradeAction(**kwargs)


def _consensus_from_payload(data: dict) -> dict[str, SymbolConsensus]:
    out: dict[str, SymbolConsensus] = {}
    for sym, row in (data.get("manager_radar") or {}).get("by_symbol", {}).items():
        symbol = str(sym).upper()
        out[sym] = SymbolConsensus(
            symbol=symbol,
            bucket=bucket_for(symbol),
            common_manager_count=int(row.get("common_manager_count") or 0),
            common_managers=list(row.get("common_managers") or []),
            common_value=float(row.get("common_value") or 0),
            tier1_manager_count=int(row.get("tier1_manager_count") or 0),
            tier1_avg_weight=float(row.get("tier1_avg_weight") or 0),
            peer_avg_weight=float(row.get("peer_avg_weight") or 0),
            put_manager_count=int(row.get("put_manager_count") or 0),
            put_managers=list(row.get("put_managers") or []),
            put_value=float(row.get("put_value") or 0),
            call_manager_count=int(row.get("call_manager_count") or 0),
            call_managers=list(row.get("call_managers") or []),
            call_value=float(row.get("call_value") or 0),
            issuers=list(row.get("issuers") or []),
            consensus_score=float(row.get("consensus_score") or 0),
        )
    return out



def _normalize_portfolio_buckets(data: dict) -> None:
    """Rewrite portfolio / card bucket ids to canonical thesis bucket taxonomy."""
    portfolio = data.get("portfolio") or {}
    by_symbol = portfolio.get("by_symbol") or []
    by_bucket: dict[str, float] = {}
    for row in by_symbol:
        sym = row.get("symbol")
        if not sym:
            continue
        row["bucket"] = bucket_for(sym)
        w = float(row.get("weight") or 0)
        by_bucket[row["bucket"]] = by_bucket.get(row["bucket"], 0.0) + w
    portfolio["by_symbol"] = by_symbol
    portfolio["by_bucket"] = [
        {"bucket": b, "weight": w} for b, w in sorted(by_bucket.items(), key=lambda x: -x[1])
    ]
    data["portfolio"] = portfolio
    for card in data.get("decision_cards") or []:
        sym = card.get("symbol")
        if sym:
            card["bucket"] = bucket_for(sym)
    for idea in data.get("ideas") or []:
        if idea.get("bucket"):
            idea["bucket"] = normalize_bucket(idea["bucket"])


def _price_universe_for_research_alpha(data: dict, scores: list[SymbolScore], gw: dict[str, float]) -> list[str]:
    symbols = set(gw) | {s.symbol for s in scores}
    for row in (data.get("quant") or {}).get("rankings") or []:
        sym = str(row.get("Ticker") or "").upper()
        if sym and bucket_for(sym) in AI_THESIS_BUCKETS:
            symbols.add(sym)
    for row in (data.get("quant") or {}).get("top_ir_book") or []:
        sym = str(row.get("symbol") or row.get("Ticker") or "").upper()
        if sym and bucket_for(sym) in AI_THESIS_BUCKETS:
            symbols.add(sym)
    return sorted(symbols)


def main() -> None:
    path = PUBLIC_DATA / "latest.json"
    if not path.exists():
        path = DATA_DIR / "latest.json"
    data = _load_json(path)
    scores = [_card_to_score(c) for c in data.get("decision_cards") or []]
    sym_in_cards = {s.symbol for s in scores}
    for row in data.get("portfolio", {}).get("by_symbol") or []:
        sym = row["symbol"]
        if sym not in sym_in_cards:
            scores.append(
                SymbolScore(
                    symbol=sym,
                    bucket=bucket_for(sym),
                    score=40.0,
                    score_components={},
                    signal_families=[],
                    signal_family_count=0,
                    manager_count=0,
                    portfolio_weight=float(row.get("weight") or 0),
                    peer_avg_weight=0.0,
                    five_day_pct=None,
                    last_price=None,
                    put_heavy=False,
                    news_count=0,
                    important_news_count=0,
                    event_types=[],
                    event_score=0.0,
                )
            )
    gw = {r["symbol"]: float(r["weight"]) for r in data.get("portfolio", {}).get("by_symbol") or []}
    consensus = _consensus_from_payload(data)
    risk = yaml.safe_load((ROOT / "config" / "risk.yaml").read_text())
    prices: dict[str, dict] = {}
    for sym in (data.get("manager_radar") or {}).get("by_symbol", {}):
        prices[sym] = {"last_price": None, "five_day_pct": None, "returns": {}}
    for card in data.get("decision_cards") or []:
        sym = card["symbol"]
        prices[sym] = {
            "last_price": card.get("last_price"),
            "five_day_pct": card.get("five_day_pct"),
            "returns": {},
        }
    sentiment = {
        str(r.get("symbol", "")).upper(): r.get("alpha_news_sentiment")
        for r in (data.get("external_signals") or {}).get("top_sentiment") or []
        if r.get("symbol")
    }
    for row in (data.get("quant") or {}).get("rankings") or []:
        sym = str(row.get("Ticker") or "").upper()
        if not sym or sym in sym_in_cards:
            continue
        bucket = bucket_for(sym)
        if bucket not in AI_THESIS_BUCKETS and sym not in gw:
            continue
        px = prices.get(sym, {})
        scores.append(
            score_symbol(
                sym,
                consensus.get(sym),
                gw.get(sym, 0.0),
                px.get("five_day_pct"),
                px.get("last_price"),
                0,
                [],
                risk,
                alpha_news_sentiment=sentiment.get(sym),
            )
        )
        sym_in_cards.add(sym)

    actions = [_row_to_action(a) for a in (data.get("portfolio_benchmark") or {}).get("action_queue") or []]

    price_symbols = _price_universe_for_research_alpha(data, scores, gw)
    print(f"Refreshing price structure for {len(price_symbols)} research-alpha symbols...")
    live_prices = fetch_prices(price_symbols)
    prices.update({sym: row for sym, row in live_prices.items() if row.get("last_price") is not None})
    price_map = {s: p.get("last_price") for s, p in live_prices.items() if p.get("last_price")}
    for sym, row in prices.items():
        if row.get("last_price") is not None:
            price_map.setdefault(sym, row["last_price"])
    portfolio_allocation = build_portfolio_allocation_block(gw, price_map, full_strategies=False)
    data["portfolio_allocation"] = portfolio_allocation
    market_overview = data.get("market_overview") or {}
    if isinstance(market_overview, dict) and market_overview.get("status") == "ok" and portfolio_allocation.get("risk"):
        risk_by = dict(market_overview.get("risk_by_strategy") or {})
        risk_by[GW_PORTFOLIO_NAME] = portfolio_allocation["risk"]
        market_overview["risk_by_strategy"] = risk_by
        data["market_overview"] = market_overview

    block = build_research_alpha_block(
        scores=scores,
        gw=gw,
        consensus=consensus,
        actions=actions,
        prices=prices,
        macro=data.get("macro") or {},
        quant=data.get("quant") or {},
        calendars=data.get("calendars") or {},
        risk=risk,
        today=data.get("as_of") or "",
        learning=(data.get("engine") or {}).get("learning"),
        paper_portfolio=data.get("paper_portfolio"),
        portfolio_allocation=portfolio_allocation,
        market_overview=data.get("market_overview"),
        flow_signal_portfolio=data.get("flow_signal_portfolio"),
        institutional_flow=data.get("institutional_flow"),
    )
    data["thesis_buckets"] = thesis_bucket_taxonomy()
    _normalize_portfolio_buckets(data)
    data["research_alpha"] = block
    data["model_targets"] = block.get("model_targets")
    risk = load_risk()
    alpha_model_rows = (block.get("model_targets") or {}).get("rows") or []
    alpha_model_weights = {
        str(row.get("symbol") or "").upper(): float(row.get("model_target_weight") or 0.0)
        for row in alpha_model_rows
        if row.get("symbol") and float(row.get("model_target_weight") or 0.0) > 0.0
    }
    book_deployment = block.get("book_deployment") or {}
    target_gross = float(book_deployment.get("target_gross_weight") or 1.0)
    invested_weight = round(
        float(book_deployment.get("invested_weight") or sum(alpha_model_weights.values())),
        6,
    )
    today = data.get("as_of") or ""
    risk_model = build_factor_risk_model(
        gw=alpha_model_weights,
        prices=prices,
        quant=data.get("quant") or {},
        consensus=consensus,
        model_targets=data.get("model_targets"),
        flow_signal_portfolio=data.get("flow_signal_portfolio"),
        portfolio_benchmark=data.get("portfolio_benchmark"),
        today=today,
    )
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
        model_targets=block.get("model_targets"),
        risk_model=risk_model,
        quant=data.get("quant") or {},
        prices=prices,
        risk=risk,
        today=today,
        portfolio_id="research_alpha_3_12m",
        portfolio_label="3–12m Alpha model portfolio",
    )
    override_stats = _optimizer_override_stats(
        alpha_model_weights,
        portfolio_construction.get("optimizer"),
    )
    book_deployment["optimizer_override"] = override_stats
    block["book_deployment"] = book_deployment
    data["research_alpha"] = block
    risk_model["portfolio_basis"]["optimizer_override"] = override_stats
    risk_model["pre_trade_optimizer"] = portfolio_construction.get("optimizer")
    data["risk_model"] = risk_model
    data["portfolio_construction"] = portfolio_construction
    data.setdefault("site", {})["built_at"] = datetime.now(timezone.utc).isoformat()
    for out in (PUBLIC_DATA / "latest.json", DATA_DIR / "latest.json"):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2))
        print(f"Wrote {out} — {block['summary']['ranked_names']} ranks, top {block['summary']['top_symbol']}")
    flow_payload = build_flow_payload(data)
    for out in (PUBLIC_DATA / "flow.json", DATA_DIR / "flow.json"):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(flow_payload, separators=(",", ":"), allow_nan=False))
        print(f"Wrote {out} — compact flow payload")

if __name__ == "__main__":
    main()
