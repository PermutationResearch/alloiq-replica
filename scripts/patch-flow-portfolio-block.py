#!/usr/bin/env python3
"""Refresh flow_signal_portfolio block in latest.json (GW compare, returns, buy/sell impact)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from invest.env import configure_runtime_environment  # noqa: E402

configure_runtime_environment()

import yaml  # noqa: E402

from invest.engine.builder import load_risk  # noqa: E402
from invest.engine.consensus import build_consensus  # noqa: E402
from invest.engine.flow_portfolio import (  # noqa: E402
    build_flow_signal_portfolio,
    flow_universe_symbols,
)
from invest.engine.scoring import SymbolScore  # noqa: E402
from invest.engine.sizing import TradeAction  # noqa: E402
from invest.engine.state import cached_manager_data  # noqa: E402
from invest.prices import fetch_prices  # noqa: E402
from invest.brief import build_flow_payload  # noqa: E402


def main() -> None:
    data = json.loads((ROOT / "public/data/latest.json").read_text())
    gw = {r["symbol"]: r["weight"] for r in data["portfolio"]["by_symbol"]}
    flow_syms = flow_universe_symbols(data.get("institutional_flow") or {})
    symbols = sorted(
        set(gw)
        | set(flow_syms)
        | {p["symbol"] for p in data.get("flow_signal_portfolio", {}).get("positions", [])}
    )
    print(f"Fetching prices for {len(symbols)} symbols...")
    prices = fetch_prices(symbols)

    scores: list[SymbolScore] = []
    for c in data.get("decision_cards", []):
        sym = c.get("symbol")
        if not sym:
            continue
        scores.append(
            SymbolScore(
                sym,
                c.get("bucket", "unmapped"),
                float(c.get("score") or 0),
                c.get("score_components") or {},
                c.get("signal_families") or [],
                int(c.get("signal_family_count") or 0),
                int(c.get("consensus_manager_count") or 0),
                float(c.get("portfolio_weight") or 0),
                0.0,
                c.get("five_day_pct"),
                c.get("last_price"),
                False,
                int(c.get("news_count") or 0),
                int(c.get("important_news_count") or 0),
                c.get("top_event_types") or [],
                float(c.get("event_score") or 0),
            )
        )

    _, fh = cached_manager_data(require_full=False)
    with open(ROOT / "config/risk.yaml") as f:
        tier1 = set(yaml.safe_load(f).get("tier1_keys", []))
    consensus = build_consensus(fh, tier1)
    for s in scores:
        row = consensus.get(s.symbol)
        if row:
            s.peer_avg_weight = row.peer_avg_weight
            s.put_heavy = row.put_heavy

    actions = [
        TradeAction(
            t["symbol"],
            t.get("bucket", ""),
            t.get("action", ""),
            t.get("trade_action", "study"),
            float(t.get("current_weight") or 0),
            float(t.get("target_weight") or 0),
            float(t.get("recommended_delta_weight") or 0),
            float(t.get("post_action_weight") or 0),
            t.get("rationale", ""),
            t.get("why", ""),
            t.get("risk_flags") or [],
            t.get("constraint_notes") or [],
            int(t.get("confidence") or 0),
            float(t.get("score") or 0),
            int(t.get("signal_family_count") or 0),
            int(t.get("manager_count") or 0),
        )
        for t in data.get("approval_tickets", [])
    ]

    block = build_flow_signal_portfolio(
        scores=scores,
        actions=actions,
        consensus=consensus,
        institutional_flow=data.get("institutional_flow") or {},
        gw=gw,
        prices=prices,
        risk=load_risk(),
    )
    data["flow_signal_portfolio"] = block
    for path in (ROOT / "public/data/latest.json", ROOT / "data/latest.json"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2))
    flow_payload = build_flow_payload(data)
    for path in (ROOT / "public/data/flow.json", ROOT / "data/flow.json"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(flow_payload, separators=(",", ":"), allow_nan=False))

    fp = block.get("flow_pressure") or {}
    perf = block.get("performance_vs_gw") or {}
    print("positions", block.get("position_count"))
    print("buy/sell", fp.get("buy_count"), fp.get("sell_count"))
    h1 = next((h for h in perf.get("horizons", []) if h.get("key") == "1m"), {})
    print("1M flow vs GW", h1.get("flow_return"), h1.get("gw_return"))


if __name__ == "__main__":
    main()
