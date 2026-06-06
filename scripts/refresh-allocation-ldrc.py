#!/usr/bin/env python3
"""Refresh market_overview + portfolio_allocation after ticker config change (IBDQ → LDRC)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from invest.config import DATA_DIR, PUBLIC_DATA
from invest.portfolio_allocation import (
    append_flow_sleeve_backtest,
    build_market_overview_block,
    build_portfolio_allocation_block,
)
from invest.positions import load_portfolio_snapshot
from invest.prices import fetch_prices


def main() -> None:
    prior_path = PUBLIC_DATA / "latest.json"
    data = json.loads(prior_path.read_text())
    snap = load_portfolio_snapshot()
    gw = snap.weights
    symbols = sorted(
        set(gw)
        | {t for sets in (data.get("portfolio_allocation") or {}).get("sets", {}).values() for t in (sets.get("tickers") or [])}
    )
    print(f"Fetching prices for {len(symbols)} symbols (incl. LDRC)...")
    price_rows = fetch_prices(symbols)
    prices = {sym: float(row["last_price"]) for sym, row in price_rows.items() if row.get("last_price")}

    print("Building market_overview + portfolio_allocation...")
    market_overview = build_market_overview_block(gw, prices, include_backtests=True, compute_all_risks=True)
    portfolio_allocation = build_portfolio_allocation_block(gw, prices, full_strategies=True)

    flow_block = data.get("flow_signal_portfolio") or {}
    if market_overview.get("status") == "ok" and flow_block.get("status") == "ok":
        market_overview = append_flow_sleeve_backtest(market_overview, flow_block)

    data["market_overview"] = market_overview
    data["portfolio_allocation"] = portfolio_allocation

    for path in (prior_path, DATA_DIR / "latest.json"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2))
        print("wrote", path)

    for set_name in ("Set 3 (Low Risk)", "Set 5 (Fixed Income)"):
        strat = (market_overview.get("strategies") or {}).get(set_name) or {}
        tickers = [p["symbol"] for p in strat.get("positions") or []]
        print(set_name, "positions:", tickers)
        if "IBDQ" in tickers:
            print("  WARNING: IBDQ still present")
        if "LDRC" in tickers:
            print("  LDRC weight:", next((p for p in strat.get("positions") or [] if p["symbol"] == "LDRC"), {}))


if __name__ == "__main__":
    main()
