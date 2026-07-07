from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from invest.config import DATA_DIR
from invest.engine.benchmark import BENCHMARK_ETFS, build_portfolio_benchmark
from invest.engine.builder import _build_actions_from_scores, _build_symbol_scores, load_risk
from invest.engine.commodity_cycle import commodity_proxy_symbols
from invest.engine.consensus import build_consensus
from invest.engine.flow_portfolio import build_flow_signal_portfolio, flow_universe_symbols, watchlist_flow_symbols
from invest.engine.macro import build_macro_block, macro_symbols
from invest.engine.manager_enrich import watchlist_symbols
from invest.engine.run_profile import run_profile
from invest.engine.state import cached_manager_data
from invest.finra_flow import build_institutional_flow_block
from invest.freshness import build_freshness_contract
from invest.pipeline_artifacts import write_single_lane_artifact
from invest.portfolio_allocation import append_portfolio_ii_strategy, build_market_overview_block
from invest.positions import load_portfolio_snapshot
from invest.prices import fetch_prices

FLOW_PRICE_CONTEXT_MAX_SYMBOLS = 360


def _flow_price_context_symbols(
    gw: dict[str, float],
    consensus: dict[str, Any],
    prior_flow: dict[str, Any],
    *,
    max_symbols: int = FLOW_PRICE_CONTEXT_MAX_SYMBOLS,
) -> list[str]:
    """Keep FINRA broad, but bound yfinance enrichment to the symbols that shape the UI."""
    ordered: list[str] = []
    seen: set[str] = set()

    def add(symbols: list[str] | tuple[str, ...] | set[str]) -> None:
        for raw in symbols:
            sym = str(raw or "").upper().strip()
            if sym and sym not in seen:
                seen.add(sym)
                ordered.append(sym)

    add(sorted(gw, key=lambda sym: -float(gw.get(sym) or 0.0)))
    add(flow_universe_symbols(prior_flow))

    def consensus_rank(sym: str) -> tuple[float, float, str]:
        row = consensus.get(sym)
        managers = float(getattr(row, "common_manager_count", 0) or 0)
        peer_weight = float(getattr(row, "peer_avg_weight", 0.0) or 0.0)
        return (-managers, -peer_weight, sym)

    add(sorted(consensus, key=consensus_rank))
    return ordered[:max_symbols]


def run_prices_lane(*, kind: str = "premarket") -> dict[str, Any]:
    latest = _load_latest()
    portfolio = load_portfolio_snapshot()
    gw = portfolio.weights
    risk = load_risk()
    manager_payloads, flat_holdings = _cached_managers()
    tier1 = set(risk.get("tier1_keys", []))
    consensus = build_consensus(flat_holdings, tier1) if flat_holdings else {}

    priority_symbols = (
        set(gw)
        | set(BENCHMARK_ETFS.values())
        | set(macro_symbols())
        | set(commodity_proxy_symbols())
        | _symbols_from_prior(latest, max_symbols=240)
    )
    symbols = sorted(priority_symbols)
    print(f"prices lane: fetching {len(symbols)} symbols")
    prices = fetch_prices(symbols)
    priced = sum(1 for sym in gw if prices.get(sym, {}).get("last_price") is not None)

    flat_prices = {
        sym: float(px["last_price"])
        for sym, px in prices.items()
        if isinstance(px, dict) and px.get("last_price") is not None
    }
    macro = build_macro_block(prices)
    try:
        market_overview = build_market_overview_block(
            gw,
            flat_prices,
            include_backtests=True,
            compute_all_risks=True,
        )
        market_overview = append_portfolio_ii_strategy(market_overview, latest.get("quant") or {}, flat_prices)
    except Exception as exc:
        market_overview = _partial_block(latest.get("market_overview"), reason=f"Market overview failed: {exc}")

    prior_benchmark = latest.get("portfolio_benchmark") if isinstance(latest.get("portfolio_benchmark"), dict) else {}
    if priced == 0 and prior_benchmark:
        portfolio_benchmark = _partial_block(
            prior_benchmark,
            reason="Price lane returned 0 current portfolio prices; preserving latest healthy benchmark cache.",
        )
        market_overview = _partial_block(
            latest.get("market_overview"),
            reason="Price lane returned 0 current portfolio prices; preserving latest market overview cache.",
        )
        macro = _partial_block(latest.get("macro"), reason="Price lane returned 0 current portfolio prices.")
    else:
        portfolio_benchmark = build_portfolio_benchmark(
            gw,
            prices,
            manager_payloads,
            tier1,
            list(prior_benchmark.get("action_queue") or []),
            list(prior_benchmark.get("exposure_gaps") or []),
        )
    payload = _lane_payload(
        latest,
        kind=kind,
        lane="prices",
        blocks={
            "portfolio_benchmark": portfolio_benchmark,
            "market_overview": market_overview,
            "macro": macro,
        },
        source_rows=[
            _source_row(
                "Market prices",
                "prices",
                "ok" if priced else "partial" if prior_benchmark else "failed",
                f"{priced}/{len(gw)} current portfolio symbols priced; {len(prices)} symbols requested.",
            )
        ],
    )
    artifact = write_single_lane_artifact(payload, lane="prices", run_kind=kind)
    print(f"prices lane artifact: {artifact['status']} ({artifact['built_at']})")
    return artifact


def run_flow_lane(*, kind: str = "premarket") -> dict[str, Any]:
    latest = _load_latest()
    profile = run_profile(kind)
    portfolio = load_portfolio_snapshot()
    gw = portfolio.weights
    risk = load_risk()
    manager_payloads, flat_holdings = _cached_managers()
    tier1 = set(risk.get("tier1_keys", []))
    consensus = build_consensus(flat_holdings, tier1) if flat_holdings else {}
    prior_flow = latest.get("institutional_flow") if isinstance(latest.get("institutional_flow"), dict) else {}
    symbols = sorted(set(gw) | set(consensus) | set(flow_universe_symbols(prior_flow)))
    price_symbols = _flow_price_context_symbols(gw, consensus, prior_flow)
    print(f"flow lane: fetching price context for {len(price_symbols)} of {len(symbols)} symbols")
    try:
        prices = fetch_prices(price_symbols)
    except Exception as exc:
        print(f"flow lane: price context unavailable, continuing without enrichment: {exc}")
        prices = {}

    try:
        institutional_flow = build_institutional_flow_block(
            symbols,
            list(gw.keys()),
            prices,
            period_days=profile.finra_period_days,
        )
        flow_status = institutional_flow.get("status") or "ok"
        if str(flow_status).lower() in {"error", "failed", "failure"}:
            reason = str(
                institutional_flow.get("reason")
                or institutional_flow.get("summary")
                or "FINRA flow returned an error block."
            )
            institutional_flow = _partial_block(prior_flow, reason=f"FINRA flow unavailable, using latest cache: {reason}")
            flow_status = "partial"
    except Exception as exc:
        institutional_flow = _partial_block(prior_flow, reason=f"FINRA flow unavailable, using latest cache: {exc}")
        flow_status = "partial"

    try:
        news = {}
        scores = _build_symbol_scores(
            sorted(set(symbols) | set(flow_universe_symbols(institutional_flow))),
            consensus=consensus,
            gw=gw,
            prices=prices,
            news=news,
            risk=risk,
            sentiment_map={},
        )
        actions = _build_actions_from_scores(scores, gw=gw, consensus=consensus, prices=prices, risk=risk)
        flow_price_syms = watchlist_flow_symbols(institutional_flow)
        if not flow_price_syms:
            flow_price_syms = flow_universe_symbols(institutional_flow)[:100]
        missing_returns = [
            s
            for s in flow_price_syms
            if not (prices.get(s, {}).get("returns") or {}).get("1m")
            or not (prices.get(s, {}).get("returns") or {}).get("3m")
        ]
        if missing_returns:
            prices.update(fetch_prices(missing_returns))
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
    except Exception as exc:
        flow_signal_portfolio = _partial_block(
            latest.get("flow_signal_portfolio"),
            reason=f"Flow portfolio rebuild failed, preserving latest cache: {exc}",
        )

    payload = _lane_payload(
        latest,
        kind=kind,
        lane="flow",
        blocks={
            "institutional_flow": institutional_flow,
            "flow_signal_portfolio": flow_signal_portfolio,
        },
        source_rows=[
            _source_row(
                "FINRA flow",
                "finra_flow",
                flow_status,
                str(institutional_flow.get("reason") or institutional_flow.get("summary") or "FINRA flow lane refreshed."),
            )
        ],
    )
    artifact = write_single_lane_artifact(payload, lane="flow", run_kind=kind)
    print(f"flow lane artifact: {artifact['status']} ({artifact['built_at']})")
    return artifact


def _lane_payload(
    latest: dict[str, Any],
    *,
    kind: str,
    lane: str,
    blocks: dict[str, Any],
    source_rows: list[dict[str, str]],
) -> dict[str, Any]:
    payload = dict(latest)
    payload.update(blocks)
    payload["as_of"] = date.today().isoformat()
    payload["session"] = kind
    site = dict(payload.get("site") or {})
    site["built_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    site["last_run_kind"] = kind
    site["report_session"] = kind
    site["source_report"] = f"{lane}_lane"
    payload["site"] = site
    payload["freshness"] = build_freshness_contract(payload, source_rows=source_rows)
    return payload


def _load_latest() -> dict[str, Any]:
    try:
        return json.loads((DATA_DIR / "latest.json").read_text())
    except Exception:
        return {}


def _cached_managers() -> tuple[list[dict[str, Any]], list[Any]]:
    cached = cached_manager_data(require_full=False)
    if not cached:
        return [], []
    return cached


def _symbols_from_prior(latest: dict[str, Any], *, max_symbols: int = 240) -> set[str]:
    symbols: set[str] = set()
    for key in ("portfolio_benchmark", "model_targets", "research_alpha", "flow_signal_portfolio"):
        block = latest.get(key)
        if not isinstance(block, dict):
            continue
        _collect_symbols(block, symbols)
    return set(sorted(symbols)[:max_symbols])


def _collect_symbols(value: Any, out: set[str]) -> None:
    if isinstance(value, dict):
        sym = value.get("symbol") or value.get("ticker")
        if isinstance(sym, str) and 1 <= len(sym) <= 12:
            out.add(sym.upper())
        for child in value.values():
            _collect_symbols(child, out)
    elif isinstance(value, list):
        for child in value:
            _collect_symbols(child, out)


def _partial_block(block: Any, *, reason: str) -> dict[str, Any]:
    out = dict(block) if isinstance(block, dict) else {}
    out["status"] = "partial"
    out["reason"] = reason
    out["partial_state"] = True
    return out


def _source_row(label: str, source: str, status: str, detail: str) -> dict[str, str]:
    return {
        "label": label,
        "source": source,
        "status": status,
        "detail": detail,
    }
